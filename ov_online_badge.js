/* === OP_V75_DOM_SHIELD_TOP_START === */
(function () {
  if (window.__OP_V75_DOM_SHIELD__) return;
  window.__OP_V75_DOM_SHIELD__ = true;
  window.__opV75ShieldHits = 0;

  if (typeof Node === "function" && Node.prototype) {
    const origRemoveChild = Node.prototype.removeChild;
    Node.prototype.removeChild = function (child) {
      if (child && child.parentNode !== this) {
        window.__opV75ShieldHits++;
        return child;
      }
      return origRemoveChild.apply(this, arguments);
    };

    const origInsertBefore = Node.prototype.insertBefore;
    Node.prototype.insertBefore = function (newNode, refNode) {
      if (refNode && refNode.parentNode !== this) {
        window.__opV75ShieldHits++;
        if (newNode === this) return newNode;
        return origInsertBefore.call(this, newNode, null);
      }
      return origInsertBefore.apply(this, arguments);
    };
  }
})();
/* === OP_V75_DOM_SHIELD_TOP_END === */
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

  // v87 opt: zero body subtree observer; refresh/applyAll run ONLY when tab visible & on relevant routes
  window.__ovOnlineSync = { refresh, applyAll, detectLang, STATE };
  refresh();
  setInterval(() => {
    if (document.hidden) return;
    if (/\/panel\/(clients|inbounds|overview|index|$)/i.test(location.pathname)) refresh();
  }, 10000);
  setInterval(() => {
    if (document.hidden) return;
    if (/\/panel\/(clients|inbounds)/i.test(location.pathname)) applyAll();
  }, 7000);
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

  // v87 opt: debounced loading sync ONLY on route transitions (zero documentElement subtree observer!)
  let ovLoadTimer = null;
  const scheduleLoadSync = () => {
    if (ovLoadTimer) return;
    ovLoadTimer = setTimeout(() => { ovLoadTimer = null; try { syncLoadingState(); } catch (_) {} }, 250);
  };
  window.addEventListener("popstate", scheduleLoadSync);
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
  const TARGET_VER = "v1.4.0";
  const EXACT_RE = /^v?1\.[0-3]\.\d+$/i;
  const BRAND_RE = /(Over-Panel\s*)v?1\.[0-3]\.\d+/gi;
  const SKIP_TAGS = new Set(["SCRIPT", "STYLE", "TEXTAREA", "INPUT", "CODE", "PRE", "NOSCRIPT"]);

  function updatePanelVersion(root) {
    if (!root) return;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      const parent = node.parentElement;
      if (!parent || SKIP_TAGS.has(parent.tagName)) continue;
      const val = node.nodeValue;
      if (!val || !/1\.[0-3]\.\d+/.test(val)) continue;

      const trimmed = val.trim();
      if (EXACT_RE.test(trimmed)) {
        node.nodeValue = val.replace(trimmed, TARGET_VER);
      } else if (BRAND_RE.test(val)) {
        BRAND_RE.lastIndex = 0;
        node.nodeValue = val.replace(BRAND_RE, "$1" + TARGET_VER);
      } else if (parent.closest(".sider-version, .op-login-mini-foot, .op-sider-meta, .op-sider-tagline")) {
        node.nodeValue = val.replace(/v?1\.[0-3]\.\d+/gi, TARGET_VER);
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
  // v87 opt: replaced documentElement characterData+subtree observer with lightweight load/route sync
  window.addEventListener("load", () => setTimeout(scheduleVerSync, 300));
  window.addEventListener("popstate", () => setTimeout(scheduleVerSync, 250));
})();
/* OV_VERSION_V120_END */
/* === OP_UI_SUITE_V22_START === */
(function () {
  if (window.__OP_UI_SUITE_V22__) return;
  window.__OP_UI_SUITE_V22__ = true;

  const STYLE_ID = "ov-ui-suite-v22-style";
  const AR_ENABLED_KEY = "op_inb_autorefresh_enabled";
  const AR_SEC_KEY = "op_inb_autorefresh_sec";
  const OP_WALLETS = [{"id": "ton", "name": "Toncoin", "symbol": "TON", "network": "TON Network", "address": "UQBOw57E94cp05dq5JHrdJAdYEG5I0FxSj6gMRlDGu6jaRwV"}, {"id": "trx", "name": "TRON", "symbol": "TRX", "network": "TRON (TRC20)", "address": "TFVPGs4Qd3xJ3JysvrPMzPJqokPSefb2D9"}, {"id": "usdt", "name": "Tether USD", "symbol": "USDT", "network": "TRC20 (TRON)", "address": "TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz"}, {"id": "bnb", "name": "BNB Smart Chain", "symbol": "BNB", "network": "BEP20 (BSC)", "address": "0x3c1ec67272F12A538E714CaBb74e079A115E1f7f"}];

  const GRID_TILES = [
    { sel: ".op-sider-overtun-btn", cls: "op-tile-overtun", order: 1 },
    { sel: ".op-sider-domains-btn", cls: "op-tile-domains", order: 2 },
    { sel: ".op-sider-direct-btn",  cls: "op-tile-direct",  order: 3 },
    { sel: ".op-sider-theme-btn",   cls: "op-tile-theme",   order: 4 },
    { sel: ".op-tg-support-item",   cls: "op-tile-tg",      order: 5 },
    { sel: ".op-sider-ovpn-btn",    cls: "op-tile-ovpn",    order: 7 }
  ];

  const SVG = {
    pin: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 17v5"/><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z"/></svg>',
    docs: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>',
    sup: '<svg width="14" height="14" viewBox="0 0 24 24" fill="rgba(251,113,133,0.28)" stroke="#fb7185" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" style="display:block;width:14px;height:14px;opacity:1;visibility:visible;"><path d="M19 14c1.49-1.46 3-3.21 3-5.5A5.5 5.5 0 0 0 16.5 3c-1.76 0-3 .5-4.5 2-1.5-1.5-2.74-2-4.5-2A5.5 5.5 0 0 0 2 8.5c0 2.3 1.5 4.05 3 5.5l7 7Z"/></svg>',
    theme: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>',
    menu: '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><line x1="4" x2="20" y1="6" y2="6"/><line x1="4" x2="20" y1="12" y2="12"/><line x1="4" x2="20" y1="18" y2="18"/></svg>',
    search: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>',
    palette: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="#f7d273" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="13.5" cy="6.5" r=".5" fill="currentColor"/><circle cx="17.5" cy="10.5" r=".5" fill="currentColor"/><circle cx="8.5" cy="7.5" r=".5" fill="currentColor"/><circle cx="6.5" cy="12.5" r=".5" fill="currentColor"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z"/></svg>',
    resellers: '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>',
    overtun: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#6ee7b7" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>',
    domains: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#7dd3fc" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>',
    direct: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#fde047" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    tileTheme: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#e2e8f0" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="13.5" cy="6.5" r=".5" fill="currentColor"/><circle cx="17.5" cy="10.5" r=".5" fill="currentColor"/><circle cx="8.5" cy="7.5" r=".5" fill="currentColor"/><circle cx="6.5" cy="12.5" r=".5" fill="currentColor"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z"/></svg>',
    tg: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#7dd3fc" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/></svg>',
    logout: '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="#fecaca" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><polyline points="16 17 21 12 16 7"/><line x1="21" x2="9" y1="12" y2="12"/></svg>',
    globe: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>',
    refresh: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-2.64-6.36"/><polyline points="21 3 21 9 15 9"/></svg>',
    chevDown: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>'
  };

  let cachedDocsHref = "";
  let autoRefreshTimer = null;

  function ensureViewport() {
    let vp = document.querySelector('meta[name="viewport"]');
    if (!vp) {
      vp = document.createElement("meta");
      vp.name = "viewport";
      vp.content = "width=device-width, initial-scale=1, maximum-scale=5, viewport-fit=cover";
      document.head.appendChild(vp);
    }
  }

  function getCurrentLangCode() {
    const el = document.querySelector(".op-sider-lang-code");
    const nc = el && el.textContent ? el.textContent.trim() : "";
    if (nc && /^[A-Za-z]{2,3}$/.test(nc)) return nc.toUpperCase();
    const menuEl = document.querySelector("aside.ant-layout-sider .ant-menu");
    const menuTxt = (menuEl ? menuEl.textContent : (document.body ? document.body.innerText.slice(0, 320) : "")) || "";
    if (/نمای کلی|ورودی‌ها|کلاینت‌ها|تنظیمات پنل/.test(menuTxt)) return "FA";
    if (/نظرة عامة|الواردات|العملاء|الإعدادات/.test(menuTxt)) return "AR";
    if (/Обзор|Подключения|Клиенты|Настройки/.test(menuTxt)) return "RU";
    if (/Genel Bakış|İstemciler|Ayarlar/.test(menuTxt)) return "TR";
    if (/概览|入站|客户端|面板设置|系統/.test(menuTxt)) return "ZH";
    if (/Resumen|Clientes|Configuración/.test(menuTxt)) return "ES";
    if (/Übersicht|Einstellungen/.test(menuTxt)) return "DE";
    if (/Aperçu|Paramètres/.test(menuTxt)) return "FR";
    if (/Огляд|Клієнти|Налаштування/.test(menuTxt)) return "UK";
    if (/Visão geral|Configurações/.test(menuTxt)) return "PT";
    if (/Tổng quan|Cài đặt/.test(menuTxt)) return "VI";
    if (/Overview|Inbounds|Clients|Panel Settings/.test(menuTxt)) return "EN";
    try {
      const lng = (localStorage.getItem("i18nextLng") || localStorage.getItem("lang") || "").trim();
      if (lng) return lng.split(/[-_]/)[0].toUpperCase();
    } catch (_) {}
    return "EN";
  }

  function isFaLang() {
    return getCurrentLangCode() === "FA";
  }

  function isDashboardRoute() {
    if (document.body.classList.contains("op-custom-studio-route") || document.getElementById("op-v22-sup-page")) return false;
    const path = window.location.pathname.replace(/\/+$/, "");
    return path === "" || path === "/panel" || /\/panel$/.test(path);
  }

  function isInboundsOrClientsRoute() {
    const p = (window.location.pathname || "").toLowerCase();
    return /\/inbounds(\/|$)/.test(p);
  }

  function getBrandLogoSrc() {
    const img = document.querySelector(".ant-layout-sider .op-sider-logo, .op-sider-logo");
    return (img && img.getAttribute("src")) || "";
  }

  function enforceVisibleSupBtn(el, sizePx, orderVal) {
    if (!el) return;
    el.style.setProperty("display", "inline-flex", "important");
    el.style.setProperty("visibility", "visible", "important");
    el.style.setProperty("opacity", "1", "important");
    el.style.setProperty("pointer-events", "auto", "important");
    el.style.setProperty("width", sizePx + "px", "important");
    el.style.setProperty("height", sizePx + "px", "important");
    el.style.setProperty("min-width", sizePx + "px", "important");
    el.style.setProperty("min-height", sizePx + "px", "important");
    el.style.setProperty("align-items", "center", "important");
    el.style.setProperty("justify-content", "center", "important");
    el.style.setProperty("padding", "0", "important");
    el.style.setProperty("margin", "0", "important");
    el.style.setProperty("background", "rgba(244, 63, 94, 0.16)", "important");
    el.style.setProperty("border", "1px solid rgba(251, 113, 133, 0.48)", "important");
    el.style.setProperty("color", "#fb7185", "important");
    el.style.setProperty("border-radius", (sizePx <= 24 ? "7px" : "9px"), "important");
    el.style.setProperty("cursor", "pointer", "important");
    el.style.setProperty("flex-shrink", "0", "important");
    if (orderVal !== undefined) {
      el.style.setProperty("order", String(orderVal), "important");
    }
  }

  /* ==================== FULL-PAGE SUPPORT (NATIVE FIRST, FULL-PAGE FALLBACK) ==================== */
  function closeInlineSupportPage() {
    const pg = document.getElementById("op-v22-sup-page");
    if (pg) pg.remove();
    const main = document.querySelector("main, .ant-layout-content");
    if (main) {
      Array.from(main.children).forEach((ch) => {
        if (ch.dataset.opV22SupHidden === "1") {
          ch.style.display = ch.dataset.opV22PrevDisp || "";
          delete ch.dataset.opV22SupHidden;
          delete ch.dataset.opV22PrevDisp;
        }
      });
    }
  }

  const OP_V24_QRS = {"UQBOw57E94cp05dq5JHrdJAdYEG5I0FxSj6gMRlDGu6jaRwV": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAMYAAADGAQMAAACzVW0eAAAABlBMVEUAAAD///+l2Z/dAAAAAnRSTlP//8i138cAAAAJcEhZcwAACxIAAAsSAdLdfvwAAAFGSURBVFiF7ZfLjcMwDEQHcAEqSa2rJBVggMsZ0jGy+VzJQ4QgoPhymPAnCfZp4Ue+kg1fh9mxcWIee3KP2YNMo3s6dAd/4vvdhYTDDefnoPyjFdEOY3UktjKue7YilmUIl2yvdVBJ1CWp903/VJJcCyOL8f/cKSRUTaVniDUvRtZjCyJTemWrY9CFKJwxj719vV02h3QTQtX8trR1dLQgPCu8DNd1Vngfr4hoAwLlWUtTEDFmWhCdYLbipI2gRrbriUyHke3Qbk3IzpYN1eJ3HdQTF64M52gBHqrLiZmyTe1LEW1E2CXRH0OZx+xDwmchHHl5b0GyM2jwCsAPrAnJ2xOVXpeU6//Uk0cl6iWBqUOjC4mXRDp0mepGfMfYjrgIzE6EgXQ39AJ7Ul1Koj8ikBzPd0TLSb5y7rli66l/Csmn9SPfyB82D+JeEQAYcAAAAABJRU5ErkJggg==", "TFVPGs4Qd3xJ3JysvrPMzPJqokPSefb2D9": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAMYAAADGAQMAAACzVW0eAAAABlBMVEUAAAD///+l2Z/dAAAAAnRSTlP//8i138cAAAAJcEhZcwAACxIAAAsSAdLdfvwAAAFMSURBVFiF7ZfBjUMxCESRfgEuya27pC3AEmEGnOwmm1yZQywUWX4+8IEBx/zdsi/5SH4s1uUrNmFXHGFNDTLDRR7MsD2wx6EGiYMr/IVNGjZCxJeNMD+3pIinIbpKhNleTvunDjoJVVJ5hj3pp5Pkqkq066XvdBIeQL4oQ9tjVdoViK+LCQcZyHPIxVVIysK8irG6oASJcA6Ig7aqN8uQzHDEMjabijERwn6MvmKIbv6eOugm4ayVUKofx3fUK0CAMNXZAo0JVyGIKCYGZgWkjAALESvfc1bkLQnCVpfF6Jxm+3jdT+Djoo49O98e9+/pJnQTE4xzI+vxUaO9JBcParLlFQVSryd4enrMvV+3E/h4nk7l9ZYh5Sm6y+MRKkQgDs+4/poYGiRfT5xs/vy/sZMw25NPTpZkDjcJUio58x/h3H/000ferS/5RG4bzHtuemZ2UAAAAABJRU5ErkJggg==", "TFWsZ269NENVV4BHMEaM9gJ8jGgee92voz": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAMYAAADGAQMAAACzVW0eAAAABlBMVEUAAAD///+l2Z/dAAAAAnRSTlP//8i138cAAAAJcEhZcwAACxIAAAsSAdLdfvwAAAFeSURBVFiF7ZdNrsMwCISRfIAcyVfnSD6AJR7MkDy3UruFRS2rcvx1QWD4idinJT/ylSzxNfz3Ut/Dr2LNHmS6iWPNfRm3w7jsQdzGYWqxbft5+Uu0InG3RcLqbsQ9GiQOrQiiLXmx5rsOKgmzZD77PX8KCdcSKnHgJc66U0nckabuzpChxFkQ9hbE7bsiRSLC+Fc+diBLoD6lGMOp/0qsJqb7UuYxJbmf9+lAEGQazs72WF1MXIOXoolpyhA9rQeZaP4UIJLmqNfFJBzpliqbLc/WhKzsrgKT3Xakcg8S/V9YXfxX0nxrQWC1cDBBNr96tJTk0numg1OPPldJWIlZmCODGfbZguQU4M1f4deJnLYWhJXYUO3Sr3Mck10pmZZDEz4mmL6MdgNyf0nAu+vQQReijPNm5TutLidsYnce52TXgDDaO79fQ4/jRQeF5J6YMD3h8elz1eTT+pFv5A8Opu7QaKEulAAAAABJRU5ErkJggg==", "0x3c1ec67272F12A538E714CaBb74e079A115E1f7f": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAMYAAADGAQMAAACzVW0eAAAABlBMVEUAAAD///+l2Z/dAAAAAnRSTlP//8i138cAAAAJcEhZcwAACxIAAAsSAdLdfvwAAAFYSURBVFiF7ZfBrQMxCESRXEBKcusuyQVY4jMDRonykyscYkWR1s8HFjwDK/ppyY98JVtsDdWxp+5p/3iW2YNM5fbQdR5LHmqnsNmDWIx8suwuHNkyWhE+Ia94g2ZElyKjiox2Iqy2HM+rvt2DSkKVUB/jP/1UkljQB27iu+8UEkSNSE2+tm3//PUgXl4WXOkx4JHRamJ30MXBpNreoUn3IDPC3P4GS9k6WhDoNYQiLHXcyg4EG3ooETsS1nI9sQFZaLPCqJnak1FXk8EeS3eBYiS1XU+sV9BgkNflg8D163IyEeOmSrzH0maaEGUW3V28m0XHaECYSI2aCxJ870E9ScOjK0flWxBftGRM6zKfXbmYpCXb3p3WJeeDYjKvqWh+hz3Po7WEXxLQ8ZFwmjsFdCHxoWNHZGYv6UGiaeQbNCEaRY6ue161XUpcJT7iLc3VgXxaP/KN/AGNgfn+UJJ5/gAAAABJRU5ErkJggg=="};
  function opV23Toast(msg){var t=document.getElementById("op-v23-toast");if(!t){t=document.createElement("div");t.id="op-v23-toast";document.body.appendChild(t);}t.textContent=msg;t.classList.add("is-show");clearTimeout(t.__tm);t.__tm=setTimeout(function(){t.classList.remove("is-show");},2000);}
  function opV23Copy(txt,cb){var fb=function(){var ta=document.createElement("textarea");ta.value=txt;ta.style.cssText="position:fixed;opacity:0";document.body.appendChild(ta);ta.select();document.execCommand("copy");ta.remove();cb();};if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(txt).then(cb).catch(fb);else fb();}
  function opV24Coin(w){
    var k=((w.symbol||"")+" "+(w.name||"")+" "+(w.id||"")).toLowerCase();
    if(k.includes("usdt")||k.includes("tether"))return{c:"#26A17B",b:"rgba(38,161,123,.16)",d:"rgba(38,161,123,.48)",g:"rgba(38,161,123,.14)",svg:'<svg width="22" height="22" viewBox="0 0 24 24" fill="none"><path d="M5 5h14v3.1h-5v2.4c3.9.2 6.6 1.1 6.6 2.3 0 1.2-2.7 2.1-6.6 2.3V20h-4v-4.9c-3.9-.2-6.6-1.1-6.6-2.3 0-1.2 2.7-2.1 6.6-2.3V8.1H5V5Zm7 8.4c2.8 0 4.8-.5 4.8-.9 0-.4-2-.9-4.8-.9s-4.8.5-4.8.9c0 .4 2 .9 4.8.9Z" fill="#26A17B"/></svg>'};
    if(k.includes("trx")||k.includes("tron"))return{c:"#FF3B5C",b:"rgba(255,59,92,.16)",d:"rgba(255,59,92,.48)",g:"rgba(255,59,92,.14)",svg:'<svg width="22" height="22" viewBox="0 0 24 24" fill="none"><path d="M3.2 4.1 20.8 7.5 11.4 20.8 3.2 4.1Zm3.6 2.5 4.8 9.2 4.9-7.2-9.7-2Z" fill="#FF3B5C"/></svg>'};
    if(k.includes("ton"))return{c:"#0098EA",b:"rgba(0,152,234,.16)",d:"rgba(0,152,234,.50)",g:"rgba(0,152,234,.15)",svg:'<svg width="22" height="22" viewBox="0 0 24 24" fill="none"><path d="M12 20.6 4.1 7.6C3.4 6.4 4.2 4.8 5.7 4.8h12.6c1.5 0 2.3 1.6 1.6 2.8L12 20.6Zm0-4.3 5-8.4H7l5 8.4Z" fill="#0098EA"/></svg>'};
    if(k.includes("bnb")||k.includes("bsc"))return{c:"#F3BA2F",b:"rgba(243,186,47,.16)",d:"rgba(243,186,47,.50)",g:"rgba(243,186,47,.14)",svg:'<svg width="22" height="22" viewBox="0 0 24 24" fill="none"><path d="M12 3 7.5 7.5 9.7 9.7 12 7.4l2.3 2.3 2.2-2.2L12 3Zm-6.8 6.8L3 12l2.2 2.2L7.4 12 5.2 9.8Zm13.6 0L16.6 12l2.2 2.2L21 12l-2.2-2.2ZM12 9.8 9.8 12 12 14.2 14.2 12 12 9.8Zm-2.3 4.5-2.2 2.2L12 21l4.5-4.5-2.2-2.2L12 16.6l-2.3-2.3Z" fill="#F3BA2F"/></svg>'};
    return{c:"#a78bfa",b:"rgba(167,139,250,.16)",d:"rgba(167,139,250,.48)",g:"rgba(167,139,250,.14)",svg:'<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#a78bfa" stroke-width="2"><polygon points="12 2 15 9 22 9 16.5 14 18.5 21 12 17 5.5 21 7.5 14 2 9 9 9 12 2"/></svg>'};
  }
  function opV24QrModal(w,m){
    var old=document.getElementById("op-v23-qrm");if(old)old.remove();
    var fa=isFaLang();
    var qrSrc=OP_V24_QRS[w.address]||("https://api.qrserver.com/v1/create-qr-code/?size=240x240&margin=2&format=png&data="+encodeURIComponent(w.address));
    var copyIco='<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>';
    var bd=document.createElement("div");bd.id="op-v23-qrm";
    bd.innerHTML='<div class="op-qrm-box" dir="'+(fa?"rtl":"ltr")+'" style="--cc:'+m.c+';--cd:'+m.d+';--cb:'+m.b+'"><div class="op-qrm-top"><div class="op-qrm-title"><span class="op-qrm-ico">'+m.svg+'</span><div><div class="op-qrm-name">'+w.name+' ('+w.symbol+')</div><div class="op-qrm-net">'+w.network+'</div></div></div><span role="button" class="op-qrm-x">×</span></div><div class="op-qrm-imgbox"><img class="op-qrm-img" src="'+qrSrc+'" alt="QR Code"/></div><div class="op-qrm-hint">'+(fa?"با اپلیکیشن کیف‌پول خود اسکن کنید":"Scan with your crypto wallet app")+'</div><code class="op-qrm-code">'+w.address+'</code><span role="button" class="op-qrm-btn">'+copyIco+'<span>'+(fa?"کپی آدرس ولت":"Copy Wallet Address")+'</span></span></div>';
    bd.onclick=function(e){if(e.target===bd)bd.remove();};bd.querySelector(".op-qrm-x").onclick=function(){bd.remove();};
    bd.querySelector(".op-qrm-btn").onclick=function(){opV23Copy(w.address,function(){opV23Toast(fa?"آدرس "+w.symbol+" کپی شد ✓":w.symbol+" copied ✓");});};
    document.body.appendChild(bd);
  }
  function showFullSupportPage(){
    var main=document.querySelector("main, .ant-layout-content");if(!main)return;closeInlineSupportPage();
    Array.from(main.children).forEach(function(ch){if(ch.id==="op-v22-sup-page")return;ch.dataset.opV22PrevDisp=ch.style.display||"";ch.dataset.opV22SupHidden="1";ch.style.display="none";});
    var fa=isFaLang(),logo=getBrandLogoSrc(),tgEl=document.querySelector(".op-tg-support-item"),tgHref=tgEl?(tgEl.getAttribute("href")||""):"";
    var copyIco='<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>';
    var qrIco='<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect width="5" height="5" x="3" y="3" rx="1"/><rect width="5" height="5" x="16" y="3" rx="1"/><rect width="5" height="5" x="3" y="16" rx="1"/><path d="M21 16h-3a2 2 0 0 0-2 2v3"/><path d="M12 7v3a2 2 0 0 1-2 2H7"/><path d="M16 12h1"/><path d="M12 21v-1"/></svg>';
    var pg=document.createElement("div");pg.id="op-v22-sup-page";pg.className="op-sup24-vip";pg.dir=fa?"rtl":"ltr";
    var cards=(OP_WALLETS&&OP_WALLETS.length)?OP_WALLETS.map(function(w,i){var m=opV24Coin(w);return '<div class="op-s24-card" style="--cc:'+m.c+';--cb:'+m.b+';--cd:'+m.d+';--cg:'+m.g+'"><div class="op-s24-ctop"><div class="op-s24-cl"><span class="op-s24-ico">'+m.svg+'</span><div><div class="op-s24-cn">'+w.name+'</div><div class="op-s24-cs">'+w.symbol+'</div></div></div><span class="op-s24-net">'+w.network+'</span></div><div class="op-s24-addr-wrap" data-i="'+i+'" title="'+(fa?"کلیک برای کپی":"Click to copy")+'"><code class="op-s24-addr">'+w.address+'</code></div><div class="op-s24-acts"><span role="button" class="op-s24-copy" data-i="'+i+'">'+copyIco+'<span>'+(fa?"کپی آدرس":"Copy Address")+'</span></span><span role="button" class="op-s24-qr" data-i="'+i+'">'+qrIco+'<span>QR</span></span></div></div>';}).join(""):"";
    var tgBtn=tgHref?'<a class="op-s24-tg" href="'+tgHref+'" target="_blank" rel="noopener">'+SVG.tg+'<span>'+(fa?"پشتیبانی تلگرام":"Telegram")+'</span></a>':"";
    pg.innerHTML='<div class="op-s24-hero"><div class="op-s24-htop"><span class="op-s24-badge">'+SVG.sup+'<span>OVER-PANEL · VIP SUPPORT</span></span><span role="button" class="op-s24-back">'+(fa?"← بازگشت به پنل":"← Back to Panel")+'</span></div><div class="op-s24-hbody"><div class="op-s24-emblem">'+(logo?'<img src="'+logo+'" alt="OP"/>':SVG.sup)+'</div><div class="op-s24-htext"><h2 class="op-s24-ttl">'+(fa?"حمایت از توسعه و پایداری Over-Panel":"Support Over-Panel Development")+'</h2><p class="op-s24-sub">'+(fa?"حمایت ارزشمند شما مستقیماً صرف توسعه امکانات جدید، آپدیت‌های امنیتی، افزایش سرعت و نگهداری مداوم پروژه می‌شود.":"Your support directly funds new features, security patches, and continuous development.")+'</p><div class="op-s24-pills"><span class="op-s24-pill ok">● '+(fa?"آدرس‌های رسمی و تاییدشده":"Official Verified Wallets")+'</span><span class="op-s24-pill">'+OP_WALLETS.length+(fa?" شبکه فعال + QR آنی":" Networks + Instant QR")+'</span>'+tgBtn+'</div></div></div></div><div class="op-s24-grid">'+cards+'</div><div class="op-s24-foot">'+(fa?"با سپاس از همراهی شما ❤️ — لطفاً پیش از انتقال، نام شبکه (Network) را دقیق بررسی کنید.":"Thank you ❤️ — Please verify the network before sending.")+'</div>';
    pg.querySelector(".op-s24-back").onclick=function(e){e.preventDefault();closeInlineSupportPage();};
    var doCopy=function(i,btnEl){var w=OP_WALLETS[i];if(!w)return;opV23Copy(w.address,function(){opV23Toast(fa?"آدرس "+w.symbol+" ("+w.network+") کپی شد ✓":w.symbol+" copied ✓");if(btnEl){var sp=btnEl.querySelector("span"),o=sp.textContent;sp.textContent=fa?"کپی شد ✓":"Copied ✓";btnEl.classList.add("ok");setTimeout(function(){sp.textContent=o;btnEl.classList.remove("ok");},1400);}});};
    pg.querySelectorAll(".op-s24-copy").forEach(function(b){b.onclick=function(e){e.stopPropagation();doCopy(+b.dataset.i,b);};});
    pg.querySelectorAll(".op-s24-addr-wrap").forEach(function(box){box.onclick=function(e){e.stopPropagation();doCopy(+box.dataset.i,box.parentElement.querySelector(".op-s24-copy"));};});
    pg.querySelectorAll(".op-s24-qr").forEach(function(b){b.onclick=function(e){e.stopPropagation();var w=OP_WALLETS[+b.dataset.i];if(w)opV24QrModal(w,opV24Coin(w));};});
    main.appendChild(pg);try{main.scrollTo({top:0,behavior:"smooth"});}catch(_){}
  }

  function openSupportPage() {
    const isNativeOpen = () => {
      const p = document.getElementById("op-sup-native-page");
      return !!(p && getComputedStyle(p).display !== "none");
    };

    const nativeBtn =
      document.querySelector(".op-sider-heart-btn, [data-op-support-heart='1']") ||
      document.querySelector("button.sidebar-donate");

    if (nativeBtn) {
      try { nativeBtn.click(); } catch (_) {}
      setTimeout(() => {
        if (!isNativeOpen()) showFullSupportPage();
      }, 150);
      return;
    }
    showFullSupportPage();
  }

  function openMobileDrawer() {
    const handle = document.querySelector("button.drawer-handle");
    if (handle) {
      handle.click();
      setTimeout(enhanceMobileDrawer, 50);
      setTimeout(enhanceMobileDrawer, 200);
    }
  }

  function closeMobileDrawer() {
    const closeBtn = document.querySelector(".ant-drawer-open .drawer-close, .ant-drawer .drawer-close");
    if (closeBtn) {
      closeBtn.click();
      return;
    }
    const mask = document.querySelector(".ant-drawer-open .ant-drawer-mask");
    if (mask) mask.click();
  }

  /* ==================== UNIFIED CLEAN CSS ==================== */
  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    const st = document.createElement("style");
    st.id = STYLE_ID;
    st.textContent = `
      @keyframes opV22Spin {
        from { transform: rotate(0deg); }
        to { transform: rotate(360deg); }
      }

      /* 1) DESKTOP SIDEBAR: TIGHT VERTICAL FLOW (ZERO DEAD GAP ABOVE GITHUB) */
      html body aside.ant-layout-sider {
        background: linear-gradient(180deg, #1b2230 0%, #141925 55%, #111621 100%) !important;
        border-inline-end: 1px solid rgba(255, 255, 255, 0.08) !important;
        transition: width 0.15s ease, min-width 0.15s ease, max-width 0.15s ease, flex-basis 0.15s ease !important;
      }
      html body aside.ant-layout-sider .ant-layout-sider-children {
        display: flex !important;
        flex-direction: column !important;
        justify-content: flex-start !important;
        height: 100% !important;
        overflow-y: auto !important;
        overflow-x: hidden !important;
        scrollbar-width: none !important;
        padding-bottom: 8px !important;
        box-sizing: border-box !important;
      }
      html body aside.ant-layout-sider .ant-layout-sider-children::-webkit-scrollbar,
      html body aside.ant-layout-sider .ant-menu::-webkit-scrollbar {
        display: none !important;
        width: 0 !important;
        height: 0 !important;
      }
      html body aside.ant-layout-sider .op-v22-stray-brand {
        display: none !important;
      }
      html body aside.ant-layout-sider .sider-utility,
      html body aside.ant-layout-sider .op-sider-lang-wrap {
        display: none !important;
        height: 0 !important;
        min-height: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
        border: none !important;
        overflow: hidden !important;
      }
      html body aside.ant-layout-sider .sider-nav,
      html body aside.ant-layout-sider .ant-menu.sider-nav,
      html body aside.ant-layout-sider .op-clean-menu-host {
        flex: 0 1 auto !important;
        flex-grow: 0 !important;
        min-height: 0 !important;
        height: auto !important;
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        margin-bottom: 0 !important;
      }
      html body aside.ant-layout-sider .ant-menu {
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        padding: 3px 8px 2px !important;
      }
      html body aside.ant-layout-sider .sider-footer {
        flex: 0 0 auto !important;
        margin-top: 3px !important;
        margin-bottom: 0 !important;
        padding: 0 8px !important;
      }
      html body aside.ant-layout-sider .op-sider-actions {
        display: block !important;
        visibility: visible !important;
        opacity: 1 !important;
        flex: 0 0 auto !important;
        margin-top: 0 !important;
        padding-top: 2px !important;
        border-top: none !important;
      }

      /* Menu Items & Straight Gold Active Indicator */
      html body aside.ant-layout-sider .ant-menu-item,
      html body aside.ant-layout-sider .ant-menu-submenu-title,
      html body aside.ant-layout-sider .op-below-routing-wrap .op-sider-resellers-nav,
      html body aside.ant-layout-sider .op-below-routing-wrap .op-moved-top-nav {
        display: flex !important;
        flex-direction: row !important;
        flex-wrap: nowrap !important;
        align-items: center !important;
        white-space: nowrap !important;
        overflow: hidden !important;
        height: 32px !important;
        line-height: 32px !important;
        min-height: 32px !important;
        margin: 1.5px 0 !important;
        padding: 0 11px !important;
        border-radius: 9px !important;
        color: rgba(235, 240, 248, 0.88) !important;
        font-size: 12.5px !important;
        font-weight: 500 !important;
        border: 1px solid transparent !important;
        position: relative !important;
        box-sizing: border-box !important;
        transition: background 0.16s ease, color 0.16s ease !important;
      }
      html body aside.ant-layout-sider .ant-menu-title-content,
      html body aside.ant-layout-sider .op-sider-resellers-lbl {
        white-space: nowrap !important;
        overflow: hidden !important;
        text-overflow: ellipsis !important;
        min-width: 0 !important;
      }
      html body aside.ant-layout-sider .ant-menu-item:hover,
      html body aside.ant-layout-sider .ant-menu-submenu-title:hover,
      html body aside.ant-layout-sider .op-below-routing-wrap .op-sider-resellers-nav:hover,
      html body aside.ant-layout-sider .op-below-routing-wrap .op-moved-top-nav:hover {
        background: rgba(255, 255, 255, 0.06) !important;
        color: #ffffff !important;
      }
      html body aside.ant-layout-sider .ant-menu-item-selected {
        background: linear-gradient(90deg, rgba(245, 196, 81, 0.22) 0%, rgba(245, 196, 81, 0.06) 100%) !important;
        border: 1px solid rgba(245, 196, 81, 0.30) !important;
        color: #f7d273 !important;
        font-weight: 600 !important;
      }
      html body aside.ant-layout-sider .ant-menu-item-selected::after {
        display: none !important;
        content: none !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-item-selected::before {
        content: "" !important;
        display: block !important;
        position: absolute !important;
        inset-inline-start: 2px !important;
        top: 6px !important;
        bottom: 6px !important;
        width: 3px !important;
        border-radius: 99px !important;
        background: #f5c451 !important;
      }
      html body aside.ant-layout-sider .ant-menu-item-selected .anticon,
      html body aside.ant-layout-sider .ant-menu-item-selected svg {
        color: #f7d273 !important;
      }
      html body aside.ant-layout-sider .op-below-routing-wrap {
        list-style: none !important;
        margin: 1.5px 0 !important;
        padding: 0 !important;
        width: 100% !important;
      }
      html body aside.ant-layout-sider .op-below-routing-wrap .op-sider-resellers-nav,
      html body aside.ant-layout-sider .op-below-routing-wrap .op-moved-top-nav {
        width: 100% !important;
        justify-content: flex-start !important;
        gap: 10px !important;
        background: transparent !important;
        box-shadow: none !important;
      }

      /* 2) TOP 4-ICON TOOLBAR (EXPANDED CENTERED + COLLAPSED 2x2) */
      html body aside.ant-layout-sider .sider-brand .brand-block {
        position: absolute !important;
        width: 0 !important;
        height: 0 !important;
        overflow: hidden !important;
        opacity: 0 !important;
        pointer-events: none !important;
      }
      html body aside.ant-layout-sider .sider-brand .brand-actions .sidebar-donate,
      html body aside.ant-layout-sider .sider-brand .brand-actions .op-sider-heart-btn {
        display: none !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand {
        position: relative !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        height: 40px !important;
        min-height: 40px !important;
        padding: 4px 10px !important;
        margin: 0 !important;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08) !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .brand-actions {
        display: flex !important;
        direction: ltr !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 12px !important;
        width: 100% !important;
        margin: 0 auto !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .brand-actions .sidebar-pin { order: 1 !important; }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .brand-actions .sidebar-docs { order: 2 !important; }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .brand-actions .op-v22-sup-btn { order: 3 !important; }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .brand-actions .sidebar-theme-cycle { order: 4 !important; }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .brand-actions .sidebar-pin,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .brand-actions .sidebar-docs,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .brand-actions .sidebar-theme-cycle {
        width: 30px !important;
        height: 30px !important;
        min-width: 30px !important;
        border-radius: 9px !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        background: rgba(255, 255, 255, 0.05) !important;
        border: 1px solid rgba(255, 255, 255, 0.09) !important;
        color: rgba(226, 232, 240, 0.88) !important;
        cursor: pointer !important;
        padding: 0 !important;
        margin: 0 !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .brand-actions .sidebar-pin:hover,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .brand-actions .sidebar-docs:hover,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .brand-actions .sidebar-theme-cycle:hover {
        background: rgba(245, 196, 81, 0.15) !important;
        border-color: rgba(245, 196, 81, 0.42) !important;
        color: #f7d273 !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-v22-collapsed-grid {
        display: none !important;
      }

      /* 3) VERSION ROW + 6 GLASS TILES + LANGUAGE BAR BELOW */
      html body aside.ant-layout-sider .op-version-bar-enhanced {
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 6px !important;
        margin: 2px 4px 3px !important;
        padding: 5px 4px 2px !important;
        border-top: 1px solid rgba(255, 255, 255, 0.09) !important;
        border-bottom: none !important;
        background: transparent !important;
        min-height: 24px !important;
      }
      html body aside.ant-layout-sider .op-v22-online-dot {
        width: 8px !important;
        height: 8px !important;
        border-radius: 50% !important;
        background: #34d399 !important;
        box-shadow: 0 0 0 3px rgba(52, 211, 153, 0.18), 0 0 10px rgba(52, 211, 153, 0.85) !important;
        display: inline-block !important;
        flex-shrink: 0 !important;
      }

      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid {
        display: grid !important;
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        direction: ltr !important;
        gap: 7px !important;
        padding: 4px 9px 6px !important;
        margin: 0 !important;
        width: 100% !important;
        box-sizing: border-box !important;
      }
      html body aside.ant-layout-sider .op-sider-tile-slot {
        min-width: 0 !important;
        width: 100% !important;
        margin: 0 !important;
        padding: 0 !important;
        position: relative !important;
        box-sizing: border-box !important;
        list-style: none !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-overtun-btn,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-domains-btn,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-direct-btn,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-theme-btn,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-tg-support-item,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-ovpn-btn,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-custom-logout-btn {
        width: 100% !important;
        min-width: 0 !important;
        margin: 0 !important;
        height: 60px !important;
        min-height: 60px !important;
        max-height: 60px !important;
        padding: 16px 5px 5px !important;
        display: flex !important;
        flex-direction: column !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 4px !important;
        text-align: center !important;
        border-radius: 12px !important;
        position: relative !important;
        box-sizing: border-box !important;
        overflow: hidden !important;
        cursor: pointer !important;
        backdrop-filter: blur(8px) !important;
        box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.12), 0 4px 12px rgba(0, 0, 0, 0.22) !important;
        transition: transform 0.16s ease, filter 0.16s ease !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-theme-btn,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-tg-support-item,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-custom-logout-btn {
        padding: 7px 5px !important;
        gap: 5px !important;
      }
      html body aside.ant-layout-sider .op-sider-tile-grid .op-sider-overtun-btn:hover,
      html body aside.ant-layout-sider .op-sider-tile-grid .op-sider-domains-btn:hover,
      html body aside.ant-layout-sider .op-sider-tile-grid .op-sider-direct-btn:hover,
      html body aside.ant-layout-sider .op-sider-tile-grid .op-sider-theme-btn:hover,
      html body aside.ant-layout-sider .op-sider-tile-grid .op-tg-support-item:hover,
      html body aside.ant-layout-sider .op-sider-tile-grid .op-custom-logout-btn:hover {
        transform: translateY(-1px) !important;
        filter: brightness(1.12) !important;
      }
      html body aside.ant-layout-sider .op-sider-tile-grid .op-sider-overtun-btn {
        background: radial-gradient(circle at 25% 15%, rgba(16, 185, 129, 0.34), rgba(6, 78, 59, 0.22) 70%, rgba(15, 23, 42, 0.55)) !important;
        border: 1px solid rgba(52, 211, 153, 0.48) !important;
      }
      html body aside.ant-layout-sider .op-sider-tile-grid .op-sider-domains-btn {
        background: radial-gradient(circle at 25% 15%, rgba(14, 165, 233, 0.34), rgba(12, 74, 110, 0.24) 70%, rgba(15, 23, 42, 0.55)) !important;
        border: 1px solid rgba(56, 189, 248, 0.48) !important;
      }
      html body aside.ant-layout-sider .op-sider-tile-grid .op-sider-direct-btn {
        background: radial-gradient(circle at 25% 15%, rgba(234, 179, 8, 0.34), rgba(113, 63, 18, 0.24) 70%, rgba(15, 23, 42, 0.55)) !important;
        border: 1px solid rgba(250, 204, 21, 0.50) !important;
      }
      html body aside.ant-layout-sider .op-sider-tile-grid .op-sider-theme-btn {
        background: radial-gradient(circle at 25% 15%, rgba(148, 163, 184, 0.22), rgba(30, 41, 59, 0.38) 70%, rgba(15, 23, 42, 0.62)) !important;
        border: 1px solid rgba(148, 163, 184, 0.34) !important;
      }
      html body aside.ant-layout-sider .op-sider-tile-grid .op-tg-support-item {
        background: radial-gradient(circle at 25% 15%, rgba(56, 189, 248, 0.30), rgba(7, 89, 133, 0.24) 70%, rgba(15, 23, 42, 0.58)) !important;
        border: 1px solid rgba(56, 189, 248, 0.44) !important;
      }
      html body aside.ant-layout-sider .op-sider-tile-grid .op-custom-logout-btn {
        background: radial-gradient(circle at 25% 15%, rgba(239, 68, 68, 0.34), rgba(127, 29, 29, 0.24) 70%, rgba(15, 23, 42, 0.62)) !important;
        border: 1px solid rgba(248, 113, 113, 0.50) !important;
        color: #fecaca !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-overtun-left {
        display: flex !important;
        flex-direction: column !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 4px !important;
        width: 100% !important;
        margin: 0 !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-overtun-ico,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-domains-ico,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-direct-ico,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-logout-ico {
        margin: 0 !important;
        width: 19px !important;
        height: 19px !important;
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        flex-shrink: 0 !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid svg {
        width: 17px !important;
        height: 17px !important;
        flex-shrink: 0 !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-overtun-pill,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-domains-pill,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-direct-pill {
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        position: absolute !important;
        top: 3px !important;
        left: 4px !important;
        right: auto !important;
        margin: 0 !important;
        padding: 0 4.5px !important;
        height: 13px !important;
        line-height: 12px !important;
        font-size: 7.5px !important;
        font-weight: 700 !important;
        border-radius: 999px !important;
        background: rgba(15, 23, 42, 0.78) !important;
        border: 1px solid rgba(255, 255, 255, 0.22) !important;
        pointer-events: none !important;
        z-index: 2 !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-overtun-pill { border-color: rgba(52, 211, 153, 0.55) !important; color: #6ee7b7 !important; }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-domains-pill { border-color: rgba(56, 189, 248, 0.55) !important; color: #7dd3fc !important; }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-direct-pill { border-color: rgba(250, 204, 21, 0.55) !important; color: #fde047 !important; }

      /* Pure CSS Short Persian Labels (Zero textContent flicker) */
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-overtun-lbl,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-domains-lbl,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-direct-lbl,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-btn-label,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-v22-theme-lbl,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-tg-support-item span,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-logout-lbl {
        font-size: 10px !important;
        line-height: 1.2 !important;
        font-weight: 600 !important;
        color: #f1f5f9 !important;
        white-space: nowrap !important;
        overflow: hidden !important;
        text-overflow: ellipsis !important;
        max-width: 96% !important;
        width: 100% !important;
        text-align: center !important;
        display: block !important;
        margin: 0 !important;
      }
      body.op-ui-fa aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-domains-lbl,
      body.op-ui-fa aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-direct-lbl,
      body.op-ui-fa aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-v22-theme-lbl {
        font-size: 0 !important;
        line-height: 0 !important;
      }
      body.op-ui-fa aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-domains-lbl::after {
        content: "دامنه و SSL" !important;
        font-size: 10px !important;
        line-height: 1.2 !important;
        font-weight: 600 !important;
        color: #f1f5f9 !important;
        display: block !important;
      }
      body.op-ui-fa aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-direct-lbl::after {
        content: "اتصال مستقیم" !important;
        font-size: 10px !important;
        line-height: 1.2 !important;
        font-weight: 600 !important;
        color: #f1f5f9 !important;
        display: block !important;
      }
      body.op-ui-fa aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-v22-theme-lbl::after {
        content: "تم پنل" !important;
        font-size: 10px !important;
        line-height: 1.2 !important;
        font-weight: 600 !important;
        color: #f1f5f9 !important;
        display: block !important;
      }

      /* Language Switcher Bar BELOW Logout & Telegram Support */
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-v22-lang-bar {
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 8px !important;
        margin: 2px 9px 6px !important;
        padding: 0 11px !important;
        height: 32px !important;
        border-radius: 10px !important;
        background: rgba(255, 255, 255, 0.05) !important;
        border: 1px solid rgba(245, 196, 81, 0.34) !important;
        color: #f1f5f9 !important;
        font-size: 11.5px !important;
        font-weight: 600 !important;
        cursor: pointer !important;
        user-select: none !important;
        box-sizing: border-box !important;
        transition: background 0.15s ease, border-color 0.15s ease !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-v22-lang-bar:hover {
        background: rgba(245, 196, 81, 0.14) !important;
        border-color: rgba(245, 196, 81, 0.62) !important;
      }
      html body aside.ant-layout-sider .op-v22-lang-bar-left {
        display: inline-flex !important;
        align-items: center !important;
        gap: 6px !important;
        color: rgba(241, 245, 249, 0.90) !important;
      }
      html body aside.ant-layout-sider .op-v22-lang-bar-right {
        display: inline-flex !important;
        align-items: center !important;
        gap: 4px !important;
        color: #f7d273 !important;
        font-weight: 800 !important;
        font-size: 11px !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-v22-lang-bar,
      html body aside.ant-layout-sider.op-is-collapsed .op-v22-lang-bar {
        display: none !important;
      }

      /* Floating Language Dropdown Portal */
      #op-v22-lang-menu {
        position: fixed !important;
        min-width: 170px !important;
        padding: 5px !important;
        border-radius: 12px !important;
        background: rgba(15, 21, 34, 0.98) !important;
        backdrop-filter: blur(14px) !important;
        border: 1px solid rgba(245, 196, 81, 0.38) !important;
        box-shadow: 0 12px 30px rgba(0, 0, 0, 0.62) !important;
        display: none !important;
        flex-direction: column !important;
        gap: 3px !important;
        z-index: 99992 !important;
      }
      #op-v22-lang-menu.is-open { display: flex !important; }
      #op-v22-lang-menu .op-v22-lang-opt {
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        padding: 7px 10px !important;
        border-radius: 8px !important;
        color: #f1f5f9 !important;
        font-size: 12px !important;
        font-weight: 600 !important;
        cursor: pointer !important;
        user-select: none !important;
      }
      #op-v22-lang-menu .op-v22-lang-opt:hover {
        background: rgba(245, 196, 81, 0.16) !important;
        color: #f7d273 !important;
      }

      /* 4) COLLAPSED DESKTOP SIDEBAR */
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-meta,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-meta,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-wordmark,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-wordmark,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tagline,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tagline,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-over-dot,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-over-dot,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .ant-menu-title-content,
      html body aside.ant-layout-sider.op-is-collapsed .ant-menu-title-content,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .ant-menu-submenu-arrow,
      html body aside.ant-layout-sider.op-is-collapsed .ant-menu-submenu-arrow,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-resellers-lbl,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-resellers-lbl {
        display: none !important;
        opacity: 0 !important;
        width: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-brand,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-brand {
        display: flex !important;
        flex-direction: column !important;
        align-items: center !important;
        justify-content: center !important;
        padding: 7px 0 3px !important;
        margin: 0 !important;
        min-height: 36px !important;
        border: none !important;
        background: transparent !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-logo,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-logo {
        width: 30px !important;
        height: 30px !important;
        margin: 0 auto !important;
        display: block !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-over-ribbon,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-over-ribbon {
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        width: 48px !important;
        height: 17px !important;
        margin: 2px auto 4px !important;
        padding: 0 3px !important;
        border-radius: 6px !important;
        background: linear-gradient(90deg, rgba(245, 196, 81, 0.14), rgba(245, 196, 81, 0.24), rgba(245, 196, 81, 0.14)) !important;
        border: 1px solid rgba(245, 196, 81, 0.42) !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-over-text,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-over-text {
        font-size: 9px !important;
        font-weight: 800 !important;
        letter-spacing: 0.8px !important;
        color: #f7d273 !important;
        -webkit-text-fill-color: #f7d273 !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .sider-brand,
      html body aside.ant-layout-sider.op-is-collapsed .sider-brand {
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        width: 100% !important;
        height: auto !important;
        padding: 4px 0 6px !important;
        margin: 0 0 3px !important;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08) !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .sider-brand .brand-actions,
      html body aside.ant-layout-sider.op-is-collapsed .sider-brand .brand-actions {
        display: none !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .sider-brand .op-v22-collapsed-grid,
      html body aside.ant-layout-sider.op-is-collapsed .sider-brand .op-v22-collapsed-grid {
        display: grid !important;
        grid-template-columns: repeat(2, 24px) !important;
        grid-auto-rows: 24px !important;
        direction: ltr !important;
        gap: 5px !important;
        width: 53px !important;
        margin: 0 auto !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .sider-brand .op-v22-cbtn,
      html body aside.ant-layout-sider.op-is-collapsed .sider-brand .op-v22-cbtn {
        width: 24px !important;
        height: 24px !important;
        border-radius: 7px !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        background: rgba(255, 255, 255, 0.06) !important;
        border: 1px solid rgba(255, 255, 255, 0.11) !important;
        color: rgba(226, 232, 240, 0.9) !important;
        cursor: pointer !important;
        padding: 0 !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .sider-brand .op-v22-cbtn-1,
      html body aside.ant-layout-sider.op-is-collapsed .sider-brand .op-v22-cbtn-1 { order: 1 !important; }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .sider-brand .op-v22-cbtn-2,
      html body aside.ant-layout-sider.op-is-collapsed .sider-brand .op-v22-cbtn-2 { order: 2 !important; }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .sider-brand .op-v22-cbtn-4,
      html body aside.ant-layout-sider.op-is-collapsed .sider-brand .op-v22-cbtn-4 { order: 4 !important; }

      html body aside.ant-layout-sider.ant-layout-sider-collapsed .ant-menu,
      html body aside.ant-layout-sider.op-is-collapsed .ant-menu {
        padding: 2px 4px !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .ant-menu-item,
      html body aside.ant-layout-sider.op-is-collapsed .ant-menu-item,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .ant-menu-submenu-title,
      html body aside.ant-layout-sider.op-is-collapsed .ant-menu-submenu-title,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-below-routing-wrap .op-sider-resellers-nav,
      html body aside.ant-layout-sider.op-is-collapsed .op-below-routing-wrap .op-sider-resellers-nav,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-below-routing-wrap .op-moved-top-nav,
      html body aside.ant-layout-sider.op-is-collapsed .op-below-routing-wrap .op-moved-top-nav {
        width: 38px !important;
        height: 31px !important;
        min-height: 31px !important;
        line-height: 31px !important;
        margin: 1.5px auto !important;
        padding: 0 !important;
        justify-content: center !important;
        border-radius: 8px !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-version-bar-enhanced,
      html body aside.ant-layout-sider.op-is-collapsed .op-version-bar-enhanced {
        flex-direction: column !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 4px !important;
        margin: 3px 8px 3px !important;
        padding: 5px 0 2px !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid {
        display: flex !important;
        flex-direction: column !important;
        align-items: center !important;
        gap: 5px !important;
        padding: 3px 0 8px !important;
        margin: 0 !important;
        width: 100% !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-slot,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-slot,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-overtun-btn,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-overtun-btn,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-domains-btn,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-domains-btn,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-direct-btn,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-direct-btn,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-theme-btn,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-theme-btn,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-tg-support-item,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-tg-support-item,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-ovpn-btn,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-ovpn-btn,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-custom-logout-btn,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-custom-logout-btn {
        width: 35px !important;
        height: 35px !important;
        min-width: 35px !important;
        min-height: 35px !important;
        padding: 0 !important;
        margin: 0 !important;
        border-radius: 9px !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 0 !important;
        font-size: 0 !important;
        line-height: 0 !important;
        overflow: hidden !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-overtun-pill,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-overtun-pill,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-domains-pill,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-domains-pill,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-direct-pill,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-direct-pill,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-overtun-lbl,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-overtun-lbl,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-domains-lbl,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-domains-lbl,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-direct-lbl,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-direct-lbl,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-btn-label,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-btn-label,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-v22-theme-lbl,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-v22-theme-lbl,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-tg-support-item span:not(:has(svg)),
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-tg-support-item span:not(:has(svg)),
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-logout-lbl,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-logout-lbl {
        display: none !important;
      }

      /* 5) FULL-PAGE SUPPORT VIEW INSIDE <main> */
      #op-v22-sup-page {
        width: 100% !important;
        max-width: 960px !important;
        margin: 8px auto 32px !important;
        padding: 4px 0 !important;
        box-sizing: border-box !important;
        color: #f1f5f9 !important;
      }
      #op-v22-sup-page .op-sup22-hero {
        display: flex !important;
        flex-wrap: wrap !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 14px !important;
        padding: 20px 22px !important;
        border-radius: 18px !important;
        background: linear-gradient(145deg, rgba(244, 63, 94, 0.16) 0%, rgba(22, 29, 44, 0.94) 55%, rgba(14, 19, 30, 0.98) 100%) !important;
        border: 1px solid rgba(251, 113, 133, 0.34) !important;
        box-shadow: 0 12px 32px rgba(0, 0, 0, 0.32) !important;
        margin-bottom: 16px !important;
      }
      #op-v22-sup-page .op-sup22-hero-left { display: flex !important; align-items: center !important; gap: 14px !important; }
      #op-v22-sup-page .op-sup22-heart-badge { width: 46px !important; height: 46px !important; border-radius: 14px !important; display: inline-flex !important; align-items: center !important; justify-content: center !important; background: rgba(244, 63, 94, 0.20) !important; border: 1px solid rgba(251, 113, 133, 0.50) !important; flex-shrink: 0 !important; }
      #op-v22-sup-page .op-sup22-heart-badge svg { width: 22px !important; height: 22px !important; }
      #op-v22-sup-page .op-sup22-title { margin: 0 0 4px 0 !important; font-size: 18px !important; font-weight: 800 !important; color: #fda4af !important; }
      #op-v22-sup-page .op-sup22-sub { margin: 0 !important; font-size: 13px !important; color: rgba(226, 232, 240, 0.80) !important; }
      #op-v22-sup-page .op-sup22-back { display: inline-flex !important; align-items: center !important; justify-content: center !important; height: 36px !important; padding: 0 16px !important; border-radius: 10px !important; background: rgba(245, 196, 81, 0.16) !important; border: 1px solid rgba(245, 196, 81, 0.48) !important; color: #f7d273 !important; font-size: 12.5px !important; font-weight: 700 !important; cursor: pointer !important; user-select: none !important; }
      #op-v22-sup-page .op-sup22-grid { display: grid !important; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)) !important; gap: 12px !important; }
      #op-v22-sup-page .op-sup22-card { padding: 16px !important; border-radius: 15px !important; background: linear-gradient(160deg, rgba(25, 34, 52, 0.92) 0%, rgba(15, 20, 32, 0.96) 100%) !important; border: 1px solid rgba(255, 255, 255, 0.09) !important; display: flex !important; flex-direction: column !important; gap: 10px !important; }
      #op-v22-sup-page .op-sup22-card-head { display: flex !important; align-items: center !important; justify-content: space-between !important; gap: 8px !important; }
      #op-v22-sup-page .op-sup22-coin { display: inline-flex !important; align-items: center !important; gap: 6px !important; }
      #op-v22-sup-page .op-sup22-name { font-size: 14px !important; font-weight: 800 !important; color: #f7d273 !important; }
      #op-v22-sup-page .op-sup22-sym { font-size: 11px !important; font-weight: 700 !important; color: rgba(226, 232, 240, 0.65) !important; }
      #op-v22-sup-page .op-sup22-net { font-size: 10.5px !important; font-weight: 700 !important; padding: 2px 8px !important; border-radius: 999px !important; background: rgba(245, 196, 81, 0.14) !important; border: 1px solid rgba(245, 196, 81, 0.34) !important; color: #f7d273 !important; direction: ltr !important; }
      #op-v22-sup-page .op-sup22-addr-row { display: flex !important; align-items: center !important; gap: 8px !important; direction: ltr !important; }
      #op-v22-sup-page .op-sup22-addr { flex: 1 1 auto !important; padding: 8px 10px !important; border-radius: 9px !important; background: rgba(9, 13, 22, 0.72) !important; border: 1px solid rgba(255, 255, 255, 0.08) !important; color: #e2e8f0 !important; font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important; font-size: 11.5px !important; word-break: break-all !important; }
      #op-v22-sup-page .op-sup22-copy { flex-shrink: 0 !important; height: 32px !important; padding: 0 12px !important; border-radius: 9px !important; display: inline-flex !important; align-items: center !important; justify-content: center !important; background: rgba(244, 63, 94, 0.22) !important; border: 1px solid rgba(251, 113, 133, 0.50) !important; color: #fecdd3 !important; font-size: 11.5px !important; font-weight: 700 !important; cursor: pointer !important; user-select: none !important; }
      #op-v22-sup-page .op-sup22-copy.is-copied { background: rgba(16, 185, 129, 0.24) !important; border-color: rgba(52, 211, 153, 0.58) !important; color: #6ee7b7 !important; }

      /* 6) AUTO-REFRESH WIDGET (INBOUNDS & CLIENTS) */
      body.op-v22-hide-inb-bars .op-inb-toolbar,
      body.op-v22-hide-inb-bars .op-v22-detected-bar {
        display: none !important;
      }
      .op-ar-host-bar {
        position: relative !important;
        min-height: 46px !important;
        padding-top: 6px !important;
        padding-bottom: 6px !important;
        overflow: visible !important;
        box-sizing: border-box !important;
      }
      #op-ar-widget.op-ar-wrap {
        box-sizing: border-box !important;
        display: inline-flex !important;
        flex-direction: row !important;
        flex-wrap: nowrap !important;
        direction: ltr !important;
        align-items: center !important;
        justify-content: center !important;
        height: 32px !important;
        min-height: 32px !important;
        max-height: 32px !important;
        padding: 0 !important;
        margin: 0 !important;
        border-radius: 10px !important;
        background: rgba(18, 25, 39, 0.92) !important;
        border: 1px solid rgba(245, 196, 81, 0.36) !important;
        box-shadow: 0 3px 12px rgba(0, 0, 0, 0.24) !important;
        overflow: hidden !important;
        flex-shrink: 0 !important;
        user-select: none !important;
        z-index: 60 !important;
      }
      #op-ar-widget.op-ar-wrap.is-active {
        border-color: rgba(52, 211, 153, 0.65) !important;
        box-shadow: 0 0 12px rgba(52, 211, 153, 0.18) !important;
      }
      @media (min-width: 769px) {
        .op-ar-host-bar > #op-ar-widget.op-ar-pinned-right {
          position: absolute !important;
          right: 12px !important;
          left: auto !important;
          top: 50% !important;
          transform: translateY(-50%) !important;
        }
        .op-ar-host-bar > #op-ar-widget.op-ar-pinned-left {
          position: absolute !important;
          left: 12px !important;
          right: auto !important;
          top: 50% !important;
          transform: translateY(-50%) !important;
        }
      }
      @media (max-width: 768px) {
        .op-ar-host-bar > #op-ar-widget {
          position: static !important;
          transform: none !important;
          margin-inline-start: auto !important;
        }
      }
      #op-ar-widget .op-ar-btn,
      #op-ar-widget .op-ar-chev {
        box-sizing: border-box !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 5px !important;
        height: 30px !important;
        min-height: 30px !important;
        max-height: 30px !important;
        line-height: 1 !important;
        white-space: nowrap !important;
        background: transparent !important;
        border: none !important;
        color: #f1f5f9 !important;
        cursor: pointer !important;
        font-size: 11.5px !important;
        font-weight: 700 !important;
      }
      #op-ar-widget .op-ar-btn { padding: 0 10px !important; }
      #op-ar-widget .op-ar-chev { width: 28px !important; padding: 0 !important; border-left: 1px solid rgba(255, 255, 255, 0.12) !important; }
      #op-ar-widget .op-ar-btn:hover,
      #op-ar-widget .op-ar-chev:hover { background: rgba(245, 196, 81, 0.15) !important; color: #f7d273 !important; }
      #op-ar-widget.is-active .op-ar-btn { color: #6ee7b7 !important; }
      #op-ar-widget .op-ar-icon { display: inline-flex !important; align-items: center !important; justify-content: center !important; width: 14px !important; height: 14px !important; }
      #op-ar-widget .op-ar-icon.is-spinning svg { animation: opV22Spin 0.55s ease !important; }
      #op-ar-widget .op-ar-dot { width: 6px !important; height: 6px !important; border-radius: 50% !important; background: #34d399 !important; box-shadow: 0 0 8px #34d399 !important; display: none !important; }
      #op-ar-widget.is-active .op-ar-dot { display: inline-block !important; }
      #op-ar-widget .op-ar-sec-tag { font-size: 10px !important; font-weight: 700 !important; color: #6ee7b7 !important; display: none !important; }
      #op-ar-widget.is-active .op-ar-sec-tag { display: inline-block !important; }

      #op-ar-portal-pop {
        box-sizing: border-box !important;
        position: fixed !important;
        top: 0;
        left: 0;
        width: 228px !important;
        max-width: calc(100vw - 20px) !important;
        padding: 12px !important;
        border-radius: 14px !important;
        background: rgba(15, 21, 34, 0.98) !important;
        backdrop-filter: blur(16px) !important;
        border: 1px solid rgba(245, 196, 81, 0.36) !important;
        box-shadow: 0 16px 36px rgba(0, 0, 0, 0.62) !important;
        display: none !important;
        flex-direction: column !important;
        gap: 10px !important;
        z-index: 99990 !important;
        color: #f1f5f9 !important;
        user-select: none !important;
      }
      #op-ar-portal-pop.is-open { display: flex !important; }
      #op-ar-portal-pop .op-arp-row { display: flex !important; align-items: center !important; justify-content: space-between !important; gap: 8px !important; width: 100% !important; font-size: 12px !important; font-weight: 600 !important; color: #f1f5f9 !important; }
      #op-ar-portal-pop .op-arp-sub { font-size: 11px !important; color: rgba(226, 232, 240, 0.72) !important; }
      #op-ar-portal-pop .op-arp-switch { width: 40px !important; min-width: 40px !important; height: 22px !important; border-radius: 999px !important; background: rgba(148, 163, 184, 0.30) !important; border: 1px solid rgba(255, 255, 255, 0.16) !important; position: relative !important; cursor: pointer !important; }
      #op-ar-portal-pop .op-arp-switch::after { content: "" !important; position: absolute !important; top: 2px !important; left: 2px !important; width: 16px !important; height: 16px !important; border-radius: 50% !important; background: #ffffff !important; transition: transform 0.18s ease !important; }
      #op-ar-portal-pop .op-arp-switch.is-on { background: #10b981 !important; border-color: #34d399 !important; }
      #op-ar-portal-pop .op-arp-switch.is-on::after { transform: translateX(18px) !important; }
      #op-ar-portal-pop .op-arp-grid { display: grid !important; grid-template-columns: repeat(4, minmax(0, 1fr)) !important; direction: ltr !important; gap: 6px !important; width: 100% !important; }
      #op-ar-portal-pop .op-arp-opt { display: flex !important; align-items: center !important; justify-content: center !important; height: 28px !important; border-radius: 8px !important; background: rgba(255, 255, 255, 0.06) !important; border: 1px solid rgba(255, 255, 255, 0.12) !important; color: rgba(226, 232, 240, 0.88) !important; font-size: 11.5px !important; font-weight: 700 !important; cursor: pointer !important; }
      #op-ar-portal-pop .op-arp-opt.is-sel { background: rgba(245, 196, 81, 0.22) !important; border-color: rgba(245, 196, 81, 0.65) !important; color: #f7d273 !important; }

      /* 7) PRO DASHBOARD & MOBILE TOPBAR / DRAWER */
      #op-m22-topbar { display: none !important; }
      body.op-m22-is-dashboard .op-m22-kpi-card { position: relative !important; overflow: hidden !important; background: linear-gradient(160deg, rgba(25, 34, 52, 0.92) 0%, rgba(15, 20, 32, 0.96) 100%) !important; border: 1px solid rgba(255, 255, 255, 0.09) !important; border-radius: 14px !important; }
      body.op-m22-is-dashboard .op-m22-kpi-card::before { content: "" !important; position: absolute !important; top: 0 !important; left: 14% !important; right: 14% !important; height: 2px !important; }
      body.op-m22-is-dashboard .op-m22-kpi-1::before { background: linear-gradient(90deg, transparent, #38bdf8, transparent) !important; }
      body.op-m22-is-dashboard .op-m22-kpi-2::before { background: linear-gradient(90deg, transparent, #818cf8, transparent) !important; }
      body.op-m22-is-dashboard .op-m22-kpi-3::before { background: linear-gradient(90deg, transparent, #c084fc, transparent) !important; }
      body.op-m22-is-dashboard .op-m22-kpi-4::before { background: linear-gradient(90deg, transparent, #f5c451, transparent) !important; }

      html body .ant-drawer.op-m22-drawer { z-index: 1250 !important; }
      html body .ant-drawer.op-m22-drawer .ant-drawer-content { background: linear-gradient(180deg, #1b2230 0%, #141925 55%, #111621 100%) !important; color: #f1f5f9 !important; }
      html body .ant-drawer.op-m22-drawer .ant-drawer-body { display: flex !important; flex-direction: column !important; padding: 0 0 max(16px, env(safe-area-inset-bottom)) 0 !important; overflow-y: auto !important; scrollbar-width: none !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-brand-card { display: flex !important; align-items: center !important; justify-content: center !important; gap: 9px !important; margin: 8px 10px 4px !important; padding: 8px 10px !important; border-radius: 13px !important; background: linear-gradient(155deg, rgba(245, 196, 81, 0.14) 0%, rgba(255, 255, 255, 0.03) 100%) !important; border: 1px solid rgba(245, 196, 81, 0.30) !important; flex-shrink: 0 !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-brand-logo { width: 30px !important; height: 30px !important; border-radius: 50% !important; object-fit: contain !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-brand-title { font-size: 13.5px !important; font-weight: 800 !important; color: #f7d273 !important; display: block !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-brand-sub { font-size: 8.5px !important; letter-spacing: 1.3px !important; color: rgba(226, 232, 240, 0.65) !important; display: block !important; }
      html body .ant-drawer.op-m22-drawer .drawer-header { display: flex !important; align-items: center !important; justify-content: center !important; height: 42px !important; padding: 3px 10px !important; border-bottom: 1px solid rgba(255, 255, 255, 0.08) !important; flex-shrink: 0 !important; }
      html body .ant-drawer.op-m22-drawer .drawer-header .brand-block,
      html body .ant-drawer.op-m22-drawer .drawer-header-actions .sidebar-donate,
      html body .ant-drawer.op-m22-drawer .drawer-header-actions .op-sider-heart-btn,
      html body .ant-drawer.op-m22-drawer .drawer-utility { display: none !important; }
      html body .ant-drawer.op-m22-drawer .drawer-header-actions { display: flex !important; direction: ltr !important; align-items: center !important; justify-content: center !important; gap: 12px !important; width: 100% !important; }
      html body .ant-drawer.op-m22-drawer .drawer-header-actions .sidebar-docs { order: 1 !important; }
      html body .ant-drawer.op-m22-drawer .drawer-header-actions .op-v22-sup-btn { order: 2 !important; }
      html body .ant-drawer.op-m22-drawer .drawer-header-actions .sidebar-theme-cycle { order: 3 !important; }
      html body .ant-drawer.op-m22-drawer .drawer-header-actions .drawer-close { order: 4 !important; }
      html body .ant-drawer.op-m22-drawer .drawer-header-actions .sidebar-docs,
      html body .ant-drawer.op-m22-drawer .drawer-header-actions .sidebar-theme-cycle,
      html body .ant-drawer.op-m22-drawer .drawer-header-actions .drawer-close { width: 32px !important; height: 32px !important; border-radius: 9px !important; display: inline-flex !important; align-items: center !important; justify-content: center !important; background: rgba(255, 255, 255, 0.06) !important; border: 1px solid rgba(255, 255, 255, 0.10) !important; color: #e2e8f0 !important; padding: 0 !important; }
      html body .ant-drawer.op-m22-drawer .drawer-menu.ant-menu { background: transparent !important; border: none !important; padding: 2px 8px !important; flex: 0 0 auto !important; }
      html body .ant-drawer.op-m22-drawer .drawer-footer { display: flex !important; align-items: center !important; justify-content: space-between !important; margin: 4px 10px 3px !important; padding: 5px 4px 2px !important; border-top: 1px solid rgba(255, 255, 255, 0.09) !important; flex-shrink: 0 !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-tile-grid { display: grid !important; grid-template-columns: repeat(2, minmax(0, 1fr)) !important; direction: ltr !important; gap: 7px !important; padding: 4px 10px 6px !important; box-sizing: border-box !important; flex-shrink: 0 !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-tile { position: relative !important; height: 58px !important; padding: 14px 5px 5px !important; border-radius: 11px !important; display: flex !important; flex-direction: column !important; align-items: center !important; justify-content: center !important; gap: 4px !important; cursor: pointer !important; overflow: hidden !important; color: #f1f5f9 !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-tile.no-pill { padding: 7px 5px !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-tile-pill { position: absolute !important; top: 3px !important; left: 4px !important; padding: 0 4.5px !important; height: 13px !important; line-height: 12px !important; font-size: 7.5px !important; font-weight: 700 !important; border-radius: 999px !important; background: rgba(15, 23, 42, 0.78) !important; border: 1px solid rgba(255, 255, 255, 0.22) !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-tile-lbl { font-size: 10px !important; font-weight: 600 !important; color: #f1f5f9 !important; white-space: nowrap !important; overflow: hidden !important; text-overflow: ellipsis !important; max-width: 96% !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-t-overtun { background: radial-gradient(circle at 25% 15%, rgba(16, 185, 129, 0.34), rgba(6, 78, 59, 0.22) 70%, rgba(15, 23, 42, 0.58)) !important; border: 1px solid rgba(52, 211, 153, 0.48) !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-t-domains { background: radial-gradient(circle at 25% 15%, rgba(14, 165, 233, 0.34), rgba(12, 74, 110, 0.24) 70%, rgba(15, 23, 42, 0.58)) !important; border: 1px solid rgba(56, 189, 248, 0.48) !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-t-direct { background: radial-gradient(circle at 25% 15%, rgba(234, 179, 8, 0.34), rgba(113, 63, 18, 0.24) 70%, rgba(15, 23, 42, 0.58)) !important; border: 1px solid rgba(250, 204, 21, 0.50) !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-t-theme { background: radial-gradient(circle at 25% 15%, rgba(148, 163, 184, 0.22), rgba(30, 41, 59, 0.38) 70%, rgba(15, 23, 42, 0.62)) !important; border: 1px solid rgba(148, 163, 184, 0.34) !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-t-tg { background: radial-gradient(circle at 25% 15%, rgba(56, 189, 248, 0.30), rgba(7, 89, 133, 0.24) 70%, rgba(15, 23, 42, 0.58)) !important; border: 1px solid rgba(56, 189, 248, 0.44) !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-t-logout { background: radial-gradient(circle at 25% 15%, rgba(239, 68, 68, 0.32), rgba(127, 29, 29, 0.24) 70%, rgba(15, 23, 42, 0.60)) !important; border: 1px solid rgba(248, 113, 113, 0.48) !important; }
      html body .ant-drawer.op-m22-drawer .op-m22-lang-bar { display: flex !important; align-items: center !important; justify-content: space-between !important; margin: 2px 10px 8px !important; padding: 0 11px !important; height: 34px !important; border-radius: 10px !important; background: rgba(255, 255, 255, 0.05) !important; border: 1px solid rgba(245, 196, 81, 0.36) !important; color: #f1f5f9 !important; font-size: 12px !important; font-weight: 600 !important; cursor: pointer !important; flex-shrink: 0 !important; }

      @media (max-width: 991px) {
        html, body, #root, .ant-layout { max-width: 100vw !important; overflow-x: clip !important; }
        .ant-table-wrapper, .ant-table-container, .ant-table-content { max-width: 100% !important; overflow-x: auto !important; -webkit-overflow-scrolling: touch !important; }
      }

      @media (max-width: 768px) {
        html body .ant-sidebar { width: 0 !important; min-width: 0 !important; max-width: 0 !important; flex: 0 0 0 !important; overflow: visible !important; }
        html body .ant-sidebar > .ant-layout-sider { display: block !important; position: fixed !important; top: 0 !important; left: -9999px !important; width: 220px !important; visibility: hidden !important; opacity: 0 !important; pointer-events: none !important; }
        html body button.drawer-handle { position: fixed !important; left: -9999px !important; opacity: 0 !important; pointer-events: none !important; }
        html body .op-quick-menu { display: none !important; }

        body.op-m22-has-panel #op-m22-topbar {
          display: flex !important; direction: ltr !important; align-items: center !important; justify-content: space-between !important; gap: 6px !important;
          position: fixed !important; top: 0 !important; left: 0 !important; right: 0 !important;
          height: calc(52px + env(safe-area-inset-top)) !important; padding: env(safe-area-inset-top) 10px 0 !important;
          background: rgba(15, 21, 32, 0.92) !important; backdrop-filter: blur(14px) !important;
          border-bottom: 1px solid rgba(245, 196, 81, 0.24) !important; z-index: 900 !important; box-sizing: border-box !important;
        }
        body.op-m22-has-panel #op-m22-topbar .op-m22-tb-menu { width: 36px !important; height: 34px !important; border-radius: 9px !important; display: inline-flex !important; align-items: center !important; justify-content: center !important; background: rgba(245, 196, 81, 0.16) !important; border: 1px solid rgba(245, 196, 81, 0.48) !important; color: #f7d273 !important; cursor: pointer !important; }
        body.op-m22-has-panel #op-m22-topbar .op-m22-tb-brand { display: inline-flex !important; align-items: center !important; justify-content: center !important; gap: 7px !important; flex: 1 1 auto !important; }
        body.op-m22-has-panel #op-m22-topbar .op-m22-tb-logo { width: 24px !important; height: 24px !important; border-radius: 50% !important; }
        body.op-m22-has-panel #op-m22-topbar .op-m22-tb-title { font-size: 13px !important; font-weight: 800 !important; color: #f7d273 !important; }
        body.op-m22-has-panel #op-m22-topbar .op-m22-tb-actions { display: inline-flex !important; direction: ltr !important; align-items: center !important; gap: 5px !important; }
        body.op-m22-has-panel #op-m22-topbar .op-m22-tb-btn { width: 32px !important; height: 32px !important; border-radius: 9px !important; display: inline-flex !important; align-items: center !important; justify-content: center !important; background: rgba(255, 255, 255, 0.06) !important; border: 1px solid rgba(255, 255, 255, 0.12) !important; color: #e2e8f0 !important; cursor: pointer !important; }
        body.op-m22-has-panel #op-m22-topbar .op-m22-tb-search { order: 1 !important; }
        body.op-m22-has-panel #op-m22-topbar .op-v22-sup-btn { order: 2 !important; }
        body.op-m22-has-panel #op-m22-topbar .op-m22-tb-theme { order: 3 !important; background: rgba(245, 196, 81, 0.11) !important; border-color: rgba(245, 196, 81, 0.36) !important; color: #f7d273 !important; }
        body.op-m22-has-panel .ant-layout-content,
        body.op-m22-has-panel main { padding: calc(58px + env(safe-area-inset-top)) 9px calc(90px + env(safe-area-inset-bottom)) !important; max-width: 100vw !important; box-sizing: border-box !important; }

        body.op-m22-is-dashboard .op-m22-kpi-grid { display: grid !important; grid-template-columns: repeat(2, minmax(0, 1fr)) !important; gap: 8px !important; margin: 0 0 9px !important; width: 100% !important; }
        body.op-m22-is-dashboard .op-m22-kpi-grid > * { width: 100% !important; max-width: 100% !important; flex: none !important; padding: 0 !important; margin: 0 !important; }
        body.op-m22-is-dashboard .op-m22-kpi-card { padding: 10px 10px 8px !important; border-radius: 13px !important; }
        body.op-m22-is-dashboard .op-m22-kpi-card canvas,
        body.op-m22-is-dashboard .op-m22-kpi-card .uplot { max-height: 42px !important; width: 100% !important; }
        .ant-modal { width: calc(100vw - 16px) !important; max-width: calc(100vw - 16px) !important; top: 14px !important; }
      }
    `;
    document.head.appendChild(st);
  }

  /* ==================== LANGUAGE DROPDOWN PORTAL ==================== */
  const OP_V25_LANGS = [
    { code: "fa", full: "fa-IR", short: "FA", label: "فارسی" },
    { code: "en", full: "en-US", short: "EN", label: "English" },
    { code: "ar", full: "ar-SA", short: "AR", label: "العربية" },
    { code: "tr", full: "tr-TR", short: "TR", label: "Türkçe" },
    { code: "ru", full: "ru-RU", short: "RU", label: "Русский" },
    { code: "zh", full: "zh-CN", short: "ZH", label: "中文" },
    { code: "es", full: "es-ES", short: "ES", label: "Español" },
    { code: "de", full: "de-DE", short: "DE", label: "Deutsch" },
    { code: "fr", full: "fr-FR", short: "FR", label: "Français" },
    { code: "uk", full: "uk-UA", short: "UK", label: "Українська" },
    { code: "pt", full: "pt-BR", short: "PT", label: "Português" },
    { code: "vi", full: "vi-VN", short: "VI", label: "Tiếng Việt" },
    { code: "id", full: "id-ID", short: "ID", label: "Indonesia" }
  ];
  const OP_V25_LS = ["i18nextLng", "lang", "locale", "language", "op_lang", "panel_lang", "xui_lang"];
  const OP_V25_CK = ["lang", "i18next", "locale"];

  const OP_V25_FLAGS = {
    FA: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="6.7" fill="#239f40"/><rect y="6.65" width="28" height="6.7" fill="#ffffff"/><rect y="13.3" width="28" height="6.7" fill="#da0000"/><path d="M0 6.5h28M0 13.5h28" stroke="#ffffff" stroke-width=".6" stroke-dasharray="1.4 1"/><g fill="#da0000"><path d="M14 7.5c.3 0 .5.4.5 1.1v2.9c0 .7-.2 1.1-.5 1.1s-.5-.4-.5-1.1V8.6c0-.7.2-1.1.5-1.1Z"/><path d="M12.2 8.2c-.8.7-1 2.2-.3 3.2.5.7 1.2 1 2.1 1-.6-.4-1.1-1-1.2-1.8-.1-.9.2-1.7.6-2.4-.5 0-.9 0-1.2 0Zm3.6 0c.8.7 1 2.2.3 3.2-.5.7-1.2 1-2.1 1 .6-.4 1.1-1 1.2-1.8.1-.9-.2-1.7-.6-2.4.5 0 .9 0 1.2 0Z"/></g></svg>',
    EN: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="20" fill="#b22234"/><g fill="#ffffff"><rect y="1.54" width="28" height="1.54"/><rect y="4.62" width="28" height="1.54"/><rect y="7.69" width="28" height="1.54"/><rect y="10.77" width="28" height="1.54"/><rect y="13.85" width="28" height="1.54"/><rect y="16.92" width="28" height="1.54"/></g><rect width="12.2" height="10.77" fill="#3c3b6e"/><g fill="#ffffff"><circle cx="2" cy="2" r=".65"/><circle cx="4.7" cy="2" r=".65"/><circle cx="7.4" cy="2" r=".65"/><circle cx="10.1" cy="2" r=".65"/><circle cx="3.35" cy="3.8" r=".65"/><circle cx="6.05" cy="3.8" r=".65"/><circle cx="8.75" cy="3.8" r=".65"/><circle cx="2" cy="5.5" r=".65"/><circle cx="4.7" cy="5.5" r=".65"/><circle cx="7.4" cy="5.5" r=".65"/><circle cx="10.1" cy="5.5" r=".65"/><circle cx="3.35" cy="7.2" r=".65"/><circle cx="6.05" cy="7.2" r=".65"/><circle cx="8.75" cy="7.2" r=".65"/><circle cx="2" cy="8.9" r=".65"/><circle cx="4.7" cy="8.9" r=".65"/><circle cx="7.4" cy="8.9" r=".65"/><circle cx="10.1" cy="8.9" r=".65"/></g></svg>',
    AR: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="20" fill="#006c35"/><path d="M5.5 7.2h17M7 9.6h14M6.5 5.4h3m2.5 0h5m2.5 0h2" stroke="#ffffff" stroke-width="1.35" stroke-linecap="round"/><path d="M6.5 14.3h14.5l1.3-.9" stroke="#ffffff" stroke-width="1.35" stroke-linecap="round" fill="none"/></svg>',
    TR: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="20" fill="#e30a17"/><circle cx="11.2" cy="10" r="5" fill="#ffffff"/><circle cx="12.6" cy="10" r="4" fill="#e30a17"/><polygon points="18.2,7.3 19,9.3 21.1,9.3 19.4,10.5 20,12.6 18.2,11.4 16.4,12.6 17,10.5 15.3,9.3 17.4,9.3" fill="#ffffff"/></svg>',
    RU: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="6.7" fill="#ffffff"/><rect y="6.65" width="28" height="6.7" fill="#0039a6"/><rect y="13.3" width="28" height="6.7" fill="#d52b1e"/></svg>',
    ZH: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="20" fill="#de2910"/><polygon points="6,2.8 6.9,5.5 9.7,5.5 7.4,7.1 8.3,9.8 6,8.1 3.7,9.8 4.6,7.1 2.3,5.5 5.1,5.5" fill="#ffde00"/><g fill="#ffde00"><circle cx="11.8" cy="3.1" r=".85"/><circle cx="13.5" cy="5.2" r=".85"/><circle cx="13.5" cy="7.9" r=".85"/><circle cx="11.8" cy="10" r=".85"/></g></svg>',
    ES: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="5" fill="#aa151b"/><rect y="5" width="28" height="10" fill="#f1bf00"/><rect y="15" width="28" height="5" fill="#aa151b"/><rect x="6.5" y="7.2" width="3.8" height="5.6" rx="1" fill="#aa151b"/><rect x="7.5" y="8.2" width="1.8" height="3.2" fill="#f1bf00"/></svg>',
    DE: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="6.7" fill="#111827"/><rect y="6.65" width="28" height="6.7" fill="#dd0000"/><rect y="13.3" width="28" height="6.7" fill="#ffce00"/></svg>',
    FR: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="9.4" height="20" fill="#002395"/><rect x="9.3" width="9.4" height="20" fill="#ffffff"/><rect x="18.6" width="9.4" height="20" fill="#ed2939"/></svg>',
    UK: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="10" fill="#0057b7"/><rect y="10" width="28" height="10" fill="#ffd700"/></svg>',
    PT: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="20" fill="#009b3a"/><polygon points="14,2.2 25.2,10 14,17.8 2.8,10" fill="#ffdf00"/><circle cx="14" cy="10" r="3.9" fill="#002776"/><path d="M10.4 9.5c2.2-.8 5-.5 7.2.9" stroke="#ffffff" stroke-width=".9" fill="none"/></svg>',
    VI: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="20" fill="#da251d"/><polygon points="14,4.2 15.4,8.5 19.9,8.5 16.3,11.1 17.7,15.4 14,12.8 10.3,15.4 11.7,11.1 8.1,8.5 12.6,8.5" fill="#ffff00"/></svg>',
    ID: '<svg viewBox="0 0 28 20" shape-rendering="geometricPrecision"><rect width="28" height="10" fill="#ce1126"/><rect y="10" width="28" height="10" fill="#ffffff"/></svg>'
  };

  function opV25FlagHtml(sh) {
    const k = (sh || "EN").toUpperCase();
    return '<span class="op-v25-flag">' + (OP_V25_FLAGS[k] || SVG.globe) + '</span>';
  }

  function opV25CleanLabel(raw, sh) {
    const f = OP_V25_LANGS.find((x) => x.short === sh);
    if (f) return f.label;
    return (raw || sh).replace(/\s*[A-Z]{2,3}$/, "").replace(/^[^\p{L}]+/u, "").trim() || sh;
  }

  const OP_V31_CFG = {"lsKeys": [], "ckKeys": [], "codes": {"FA": "fa-IR", "AR": "ar-EG", "RU": "ru-RU", "TR": "tr-TR", "ZH": "zh-CN", "ES": "es-ES", "UK": "uk-UA", "PT": "pt-BR", "VI": "vi-VN", "ID": "id-ID"}, "webBase": "/tQCdYY09mxIAmn9nyv/"};

  function opV31FormatForSample(sample, item) {
    const sh = (item.short || "EN").toUpperCase();
    const low = sh.toLowerCase();
    const hyph = (item.full || (low + "-" + sh)).replace("_", "-");
    const under = hyph.replace("-", "_");
    const s = String(sample || "").trim();
    if (/^[a-z]{2}_[A-Z]{2}$/.test(s)) return under;
    if (/^[a-z]{2}-[A-Z]{2}$/.test(s)) return hyph;
    if (/^[a-z]{2}$/i.test(s)) return low;
    if (OP_V31_CFG.codes && OP_V31_CFG.codes[sh]) return OP_V31_CFG.codes[sh];
    return hyph;
  }

  function opV31IsLangValue(val) {
    return /^(fa|en|ar|ru|tr|zh|es|de|fr|uk|pt|vi|id)([-_][a-zA-Z]{2,4})?$/i.test(String(val || "").trim());
  }

  function opV31PatchJsonObj(obj, item, depth) {
    if (!obj || typeof obj !== "object" || depth > 4) return false;
    let changed = false;
    for (const k of Object.keys(obj)) {
      const v = obj[k];
      if (typeof v === "string") {
        if ((/lang|locale|lng|i18n/i.test(k) && (v.length <= 10 || opV31IsLangValue(v))) || (k === "lang" || k === "locale" || k === "language")) {
          obj[k] = opV31FormatForSample(v, item);
          changed = true;
        }
      } else if (v && typeof v === "object" && !Array.isArray(v)) {
        if (opV31PatchJsonObj(v, item, depth + 1)) changed = true;
      }
    }
    return changed;
  }

  function opV31SetCookieAllPaths(name, val) {
    const paths = new Set(["/"]);
    const wb = (OP_V31_CFG.webBase || "/").trim();
    if (wb && wb !== "/") {
      const clean = "/" + wb.replace(/^\/+|\/+$/g, "");
      paths.add(clean);
      paths.add(clean + "/");
      paths.add(clean + "/panel");
      paths.add(clean + "/panel/");
    }
    const m = window.location.pathname.match(/^(\/[^\/]+)/);
    if (m && m[1]) {
      paths.add(m[1]);
      paths.add(m[1] + "/");
      paths.add(m[1] + "/panel");
      paths.add(m[1] + "/panel/");
    }
    paths.forEach((p) => {
      try {
        document.cookie = name + "=" + encodeURIComponent(val) + "; path=" + p + "; max-age=31536000; SameSite=Lax";
      } catch (_) {}
    });
  }

  function opV31RuntimeApplyStorageAndCookies(item) {
    const sh = (item.short || "EN").toUpperCase();
    const defaultCode = (OP_V31_CFG.codes && OP_V31_CFG.codes[sh]) || item.domCode || item.full || item.code || sh.toLowerCase();

    // 1) Scan & update EVERY existing localStorage & sessionStorage key that holds a language value (plain or JSON)
    [window.localStorage, window.sessionStorage].forEach((store) => {
      if (!store) return;
      try {
        for (let i = 0; i < store.length; i++) {
          const k = store.key(i);
          if (!k) continue;
          const v = store.getItem(k);
          if (v == null) continue;
          const vt = v.trim();
          if (vt.startsWith("{") && vt.endsWith("}")) {
            try {
              const parsed = JSON.parse(vt);
              if (opV31PatchJsonObj(parsed, item, 0)) {
                store.setItem(k, JSON.stringify(parsed));
              }
            } catch (_) {}
          } else if (opV31IsLangValue(vt) && (/lang|loc|i18n|lng|over|panel|xui|ui/i.test(k) || vt.length <= 6)) {
            store.setItem(k, opV31FormatForSample(vt, item));
          } else if (/^(i18nextLng|lang|locale|language|op_lang|panel_lang|overpanel_lang|over-panel-lang|ui_lang)$/i.test(k)) {
            store.setItem(k, opV31FormatForSample(vt, item));
          }
        }
      } catch (_) {}
    });

    // 2) Ensure statically discovered bundle localStorage keys are set with exact bundle code
    try {
      const targetLs = (OP_V31_CFG.lsKeys && OP_V31_CFG.lsKeys.length) ? OP_V31_CFG.lsKeys : ["i18nextLng", "lang", "locale"];
      targetLs.forEach((k) => {
        const cur = localStorage.getItem(k);
        if (cur && cur.trim().startsWith("{")) {
          try {
            const parsed = JSON.parse(cur);
            if (opV31PatchJsonObj(parsed, item, 0)) localStorage.setItem(k, JSON.stringify(parsed));
            return;
          } catch (_) {}
        }
        if (/lang|loc|i18n|lng/i.test(k)) {
          localStorage.setItem(k, cur ? opV31FormatForSample(cur, item) : defaultCode);
        }
      });
    } catch (_) {}

    // 3) Scan existing cookies + statically discovered cookie keys and update on ALL path prefixes (eliminates shadowed cookies)
    const updatedCk = new Set();
    try {
      document.cookie.split(";").forEach((part) => {
        const eq = part.indexOf("=");
        if (eq === -1) return;
        const name = part.slice(0, eq).trim();
        const val = decodeURIComponent(part.slice(eq + 1).trim());
        if (/lang|loc|i18n|lng/i.test(name) || opV31IsLangValue(val)) {
          opV31SetCookieAllPaths(name, opV31FormatForSample(val, item));
          updatedCk.add(name);
        }
      });
    } catch (_) {}

    const targetCk = (OP_V31_CFG.ckKeys && OP_V31_CFG.ckKeys.length) ? OP_V31_CFG.ckKeys : ["lang"];
    targetCk.forEach((ck) => {
      if (!updatedCk.has(ck)) {
        opV31SetCookieAllPaths(ck, defaultCode);
      }
    });

    // 4) Trigger live i18next / storage event if available
    try {
      if (window.i18next && typeof window.i18next.changeLanguage === "function") {
        window.i18next.changeLanguage(defaultCode);
      }
    } catch (_) {}
    try {
      window.dispatchEvent(new Event("storage"));
    } catch (_) {}
  }

  function opV31FindNativeLangOptions() {
    const out = [];
    const seen = new Set();
    const pushIf = (el) => {
      if (!el || seen.has(el) || el.closest(".op-v25-lang-wrap, .op-v23-lang-drawer")) return;
      seen.add(el);
      out.push(el);
    };
    document.querySelectorAll(".op-sider-lang-opt, .op-sider-lang-item, .op-lang-opt, .op-lang-item").forEach(pushIf);
    const wrap = document.querySelector(".op-sider-lang-wrap");
    if (wrap && !out.length) {
      wrap.querySelectorAll("[data-lang], [data-code], [data-locale], li, button, a, [role='menuitem'], [role='option']").forEach((el) => {
        if (el.classList.contains("op-sider-lang-btn")) return;
        if ((el.textContent || "").trim()) pushIf(el);
      });
    }
    return out;
  }

  function opV25SwitchLang(item) {
    const targetShort = (item.short || "EN").toUpperCase();
    const prevLang = getCurrentLangCode();
    const nWrap = document.querySelector(".op-sider-lang-wrap");

    const matchEl = (el) => {
      const t = (el.textContent || "").trim().toLowerCase();
      const dc = (el.getAttribute("data-lang") || el.getAttribute("data-code") || el.getAttribute("data-value") || el.getAttribute("data-locale") || "").toLowerCase();
      if (item.nativeText && t === item.nativeText.toLowerCase()) return true;
      if (dc && dc.split(/[-_]/)[0] === targetShort.toLowerCase()) return true;
      if (item.label && t.includes(item.label.toLowerCase())) return true;
      return new RegExp("(^|\\b|\\s|\\()" + targetShort + "($|\\b|\\s|\\))", "i").test(t);
    };

    const finishWithFallback = () => {
      setTimeout(() => {
        const now = getCurrentLangCode();
        if (now === targetShort && now !== prevLang) return;
        opV31RuntimeApplyStorageAndCookies(item);
        setTimeout(() => {
          if (getCurrentLangCode() !== targetShort) window.location.reload();
        }, 160);
      }, 420);
    };

    if (item.nativeEl && document.contains(item.nativeEl)) {
      if (nWrap) nWrap.style.setProperty("pointer-events", "auto", "important");
      try { item.nativeEl.click(); } catch (_) {}
      if (nWrap) setTimeout(() => nWrap.style.setProperty("pointer-events", "none", "important"), 200);
      finishWithFallback();
      return;
    }

    const nb = document.querySelector(".op-sider-lang-btn");
    if (nb) {
      if (nWrap) nWrap.style.setProperty("pointer-events", "auto", "important");
      try { nb.click(); } catch (_) {}
      setTimeout(() => {
        const opts = opV31FindNativeLangOptions();
        const hit = opts.find(matchEl);
        if (hit) {
          try { hit.click(); } catch (_) {}
          if (nWrap) setTimeout(() => nWrap.style.setProperty("pointer-events", "none", "important"), 200);
          finishWithFallback();
        } else {
          if (nWrap) nWrap.style.setProperty("pointer-events", "none", "important");
          opV31RuntimeApplyStorageAndCookies(item);
          setTimeout(() => window.location.reload(), 160);
        }
      }, 120);
      return;
    }

    opV31RuntimeApplyStorageAndCookies(item);
    setTimeout(() => window.location.reload(), 160);
  }

  function openLangMenu(anchorEl) {
    const wrap = anchorEl.closest(".op-v25-lang-wrap") || anchorEl.parentElement || document.body;
    let drawer = wrap.querySelector(".op-v23-lang-drawer");
    if (drawer && drawer.classList.contains("is-open")) {
      drawer.classList.remove("is-open");
      anchorEl.classList.remove("is-open");
      return;
    }
    document.querySelectorAll(".op-v23-lang-drawer.is-open").forEach((x) => x.classList.remove("is-open"));
    document.querySelectorAll(".op-v22-lang-bar.is-open, .op-m22-lang-bar.is-open").forEach((x) => x.classList.remove("is-open"));

    if (!drawer) {
      drawer = document.createElement("div");
      drawer.className = "op-v23-lang-drawer op-v26-lang-overlay";
      wrap.appendChild(drawer);
    } else {
      drawer.classList.add("op-v26-lang-overlay");
    }

    const nb = document.querySelector(".op-sider-lang-btn");
    let nOpts = opV31FindNativeLangOptions();
    if (!nOpts.length && nb) {
      try { nb.click(); nOpts = opV31FindNativeLangOptions(); nb.click(); } catch (_) {}
    }

    const seen = {};
    const list = [];
    const rawList = nOpts.length >= 2
      ? nOpts.map((el) => {
          const t = (el.textContent || "").trim();
          const dc = (el.getAttribute("data-lang") || el.getAttribute("data-code") || el.getAttribute("data-value") || el.getAttribute("data-locale") || "").trim();
          let sh = dc ? dc.split(/[-_]/)[0].toUpperCase() : ((t.match(/([A-Z]{2})(?:-[A-Z]{2})?$/) || t.match(/\b([A-Z]{2})\b/) || [])[1] || "");
          const b = OP_V25_LANGS.find((x) => (sh && x.short === sh) || t.toLowerCase().includes(x.label.toLowerCase()));
          if (!sh && b) sh = b.short;
          sh = sh || "EN";
          return {
            code: dc || (b ? b.code : sh.toLowerCase()),
            full: b ? b.full : (dc || sh.toLowerCase()),
            domCode: dc,
            short: sh,
            label: opV25CleanLabel(t, sh),
            nativeText: t,
            nativeEl: el
          };
        })
      : OP_V25_LANGS.map((x) => ({ ...x, domCode: (OP_V31_CFG.codes && OP_V31_CFG.codes[x.short]) || "", nativeText: "", nativeEl: null }));

    rawList.forEach((it) => { if (!seen[it.short]) { seen[it.short] = 1; list.push(it); } });
    list.sort((a, b) => {
      const rank = (x) => x.short === "FA" ? 0 : (x.short === "EN" ? 1 : 2);
      return rank(a) - rank(b);
    });

    const cur = getCurrentLangCode();
    drawer.innerHTML =
      '<div class="op-ld-hd"><span>' + (isFaLang() ? "انتخاب زبان پنل" : "Panel Language") + '</span><b>' + list.length + '</b></div>' +
      '<div class="op-ld-grid26"></div>';
    const box = drawer.querySelector(".op-ld-grid26");
    list.forEach((l) => {
      const act = l.short === cur;
      const pill = document.createElement("div");
      pill.setAttribute("role", "button");
      pill.setAttribute("tabindex", "0");
      pill.className = "op-ld-pill26" + (act ? " act" : "");
      pill.innerHTML =
        opV25FlagHtml(l.short) +
        '<span class="op-ld-p26-name">' + l.label + '</span>' +
        (act ? '<span class="op-ld-p26-chk">✓</span>' : "");
      pill.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        drawer.classList.remove("is-open");
        anchorEl.classList.remove("is-open");
        opV23Toast(l.label + " ...");
        opV25SwitchLang(l);
      });
      box.appendChild(pill);
    });

    drawer.classList.add("is-open");
    anchorEl.classList.add("is-open");

    const sider = anchorEl.closest("aside.ant-layout-sider");
    if (sider && !sider.dataset.opV25LangLeave) {
      sider.dataset.opV25LangLeave = "1";
      sider.addEventListener("mouseleave", () => {
        document.querySelectorAll(".op-v23-lang-drawer.is-open").forEach((x) => x.classList.remove("is-open"));
        document.querySelectorAll(".op-v22-lang-bar.is-open").forEach((x) => x.classList.remove("is-open"));
      });
    }
    if (!window.__opV25LangOutsideClick) {
      window.__opV25LangOutsideClick = true;
      document.addEventListener("click", (ev) => {
        if (ev.target.closest(".op-v25-lang-wrap, .op-v23-lang-drawer, .op-m22-lang-bar")) return;
        document.querySelectorAll(".op-v23-lang-drawer.is-open").forEach((x) => x.classList.remove("is-open"));
        document.querySelectorAll(".op-v22-lang-bar.is-open, .op-m22-lang-bar.is-open").forEach((x) => x.classList.remove("is-open"));
      });
    }
  }

  /* ==================== DESKTOP SIDEBAR ENGINE ==================== */
  function findMovableUnit(el, sider, allTargets) {
    let cur = el;
    const parent = el.parentElement;
    if (
      parent &&
      parent !== sider &&
      !parent.classList.contains("ant-layout-sider-children") &&
      !parent.classList.contains("ant-menu") &&
      !parent.classList.contains("op-sider-tile-grid") &&
      parent.tagName !== "UL" &&
      parent.children.length <= 2
    ) {
      const hasOtherTile = allTargets.some((other) => other !== el && parent.contains(other));
      if (!hasOtherTile) cur = parent;
    }
    return cur;
  }

  function cleanHeaderAndMenu(sider) {
    sider.querySelectorAll("div, span, p").forEach((el) => {
      if (el.closest(".op-sider-brand, .ant-menu, .op-sider-tile-grid, .op-v22-lang-bar, button, a")) return;
      if (el.children.length === 0 && (el.textContent || "").trim() === "Over-Panel") {
        el.classList.add("op-v22-stray-brand");
      }
    });
    const menu = sider.querySelector(".ant-menu");
    if (menu && menu.parentElement && menu.parentElement !== sider) {
      const mp = menu.parentElement;
      if (!mp.classList.contains("ant-layout-sider-children") && !mp.querySelector(".op-sider-brand, input")) {
        mp.classList.add("op-clean-menu-host");
      }
    }
  }

  function ensureDesktopHeartSync(brandBar) {
    if (!brandBar) return;
    const actions = brandBar.querySelector(".brand-actions");
    if (actions) {
      const docs = actions.querySelector(".sidebar-docs");
      if (docs && docs.getAttribute("href")) cachedDocsHref = docs.getAttribute("href");
      let supBtn = actions.querySelector(".op-v22-sup-btn");
      if (!supBtn) {
        supBtn = document.createElement("button");
        supBtn.type = "button";
        supBtn.className = "op-v22-sup-btn op-v25-heart-exp";
        supBtn.setAttribute("aria-label", "Support");
        supBtn.innerHTML = SVG.sup;
        supBtn.addEventListener("click", (e) => {
          e.preventDefault();
          e.stopPropagation();
          openSupportPage();
        });
        actions.appendChild(supBtn);
      }
    }
  }

  function applyDesktopToolbar(sider) {
    const brandBar = sider.querySelector(".sider-brand");
    if (!brandBar) return;

    ensureDesktopHeartSync(brandBar);

    // Lightweight dedicated observer ONLY on .sider-brand -> 0ms re-attach if React re-renders header (zero blink!)
    if (!brandBar.dataset.opV25HeartObs) {
      brandBar.dataset.opV25HeartObs = "1";
      const hObs = new MutationObserver(() => ensureDesktopHeartSync(brandBar));
      hObs.observe(brandBar, { childList: true, subtree: true });
    }
    if (!sider.dataset.opV25HoverHook) {
      sider.dataset.opV25HoverHook = "1";
      sider.addEventListener("mouseenter", () => ensureDesktopHeartSync(sider.querySelector(".sider-brand")));
    }

    let grid = brandBar.querySelector(".op-v22-collapsed-grid");
    if (!grid) {
      grid = document.createElement("div");
      grid.className = "op-v22-collapsed-grid";
      const mk = (cls, tip, icon, fn) => {
        const b = document.createElement("button");
        b.type = "button";
        b.className = cls;
        if (tip) b.title = tip;
        b.innerHTML = icon;
        b.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); fn(); });
        return b;
      };
      const bPin = mk("op-v22-cbtn op-v22-cbtn-1", "پین منو", SVG.pin, () => { const el = document.querySelector(".sidebar-pin"); if (el) el.click(); });
      const bDocs = mk("op-v22-cbtn op-v22-cbtn-2", "مستندات", SVG.docs, () => { const el = document.querySelector(".sidebar-docs"); const href = (el && el.getAttribute("href")) || cachedDocsHref; if (href) window.open(href, "_blank", "noopener,noreferrer"); });
      const bTheme = mk("op-v22-cbtn op-v22-cbtn-4", "حالت شب", SVG.theme, () => { const el = document.querySelector("#theme-cycle, #theme-cycle-drawer, .sidebar-theme-cycle"); if (el) el.click(); });
      const bSup = mk("op-v22-sup-btn op-v25-heart-col", "", SVG.sup, openSupportPage);
      grid.append(bPin, bDocs, bTheme, bSup);
      brandBar.appendChild(grid);
    }
  }

  function enhanceVersionBar(sider) {
    const verLink = sider.querySelector(".sider-version");
    if (!verLink) return;
    const verRow = (verLink.parentElement && verLink.parentElement !== sider && verLink.parentElement.children.length <= 3)
      ? verLink.parentElement
      : verLink;

    verRow.classList.add("op-version-bar-enhanced");

    if (!verRow.querySelector(".op-v22-online-dot")) {
      const dot = document.createElement("span");
      dot.className = "op-v22-online-dot";
      dot.title = "Online";
      verRow.appendChild(dot);
    }
  }

  function layoutBottomTilesAndLang(sider) {
    const found = [];
    for (const item of GRID_TILES) {
      const el = sider.querySelector(item.sel);
      if (el) found.push({ el, ...item });
    }
    if (found.length < 2) return;

    const allEls = found.map((x) => x.el);
    let grid = sider.querySelector(".op-sider-tile-grid");
    const actionsBox = sider.querySelector(".op-sider-actions");
    const childrenBox = sider.querySelector(".ant-layout-sider-children") || sider;

    if (!grid) {
      grid = document.createElement("div");
      grid.className = "op-sider-tile-grid";
      if (actionsBox) {
        actionsBox.appendChild(grid);
      } else {
        const firstUnit = findMovableUnit(found[0].el, sider, allEls);
        if (firstUnit.parentElement) firstUnit.parentElement.insertBefore(grid, firstUnit);
        else childrenBox.appendChild(grid);
      }
    } else if (actionsBox && !actionsBox.contains(grid)) {
      actionsBox.appendChild(grid);
    }

    for (const item of found) {
      const unit = findMovableUnit(item.el, sider, allEls);
      unit.classList.add("op-sider-tile-slot", item.cls);
      unit.style.order = String(item.order);
      if (unit.parentElement !== grid) grid.appendChild(unit);
    }

    const themeBtn = grid.querySelector(".op-sider-theme-btn");
    if (themeBtn) {
      const lblSpan = themeBtn.querySelector(".op-sider-btn-label") || Array.from(themeBtn.querySelectorAll("span")).pop();
      if (lblSpan && !lblSpan.classList.contains("op-v22-theme-lbl")) {
        lblSpan.classList.add("op-v22-theme-lbl");
      }
    }

    const fa = isFaLang();
    const logoutText = fa ? "خروج" : "Logout";
    let outBtn = grid.querySelector(".op-custom-logout-btn");
    if (!outBtn) {
      outBtn = document.createElement("button");
      outBtn.type = "button";
      outBtn.className = "op-sider-tile-slot op-custom-logout-btn";
      outBtn.style.order = "6";
      outBtn.innerHTML = '<span class="op-logout-ico">' + SVG.logout + '</span><span class="op-logout-lbl">' + logoutText + '</span>';
      outBtn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        const nativeItem =
          sider.querySelector(".sider-utility .ant-menu-item, .sider-utility a, .sider-utility button") ||
          document.querySelector(".drawer-utility .ant-menu-item");
        if (nativeItem) nativeItem.click();
      });
      grid.appendChild(outBtn);
    } else {
      const lbl = outBtn.querySelector(".op-logout-lbl");
      if (lbl && lbl.textContent !== logoutText) lbl.textContent = logoutText;
    }

    const code = getCurrentLangCode();
    const langObj = OP_V25_LANGS.find((x) => x.short === code);
    const langLabel = fa ? "تغییر زبان" : "Language";
    const activeName = langObj ? langObj.label : code;
    let langWrap = sider.querySelector(".op-v25-lang-wrap");
    if (!langWrap) {
      langWrap = document.createElement("div");
      langWrap.className = "op-v25-lang-wrap";
    }
    let langBar = langWrap.querySelector(".op-v22-lang-bar");
    if (!langBar) {
      langBar = document.createElement("div");
      langBar.setAttribute("role", "button");
      langBar.setAttribute("tabindex", "0");
      langBar.className = "op-v22-lang-bar";
      langBar.innerHTML =
        '<span class="op-v22-lang-bar-left">' + SVG.globe + '<span class="op-v22-lang-title">' + langLabel + '</span></span>' +
        '<span class="op-v22-lang-bar-right"><span class="op-v25-cur-flag">' + opV25FlagHtml(code) + '</span><span class="op-v22-lang-code">' + activeName + '</span>' + SVG.chevDown + '</span>';
      langBar.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        openLangMenu(langBar);
      });
      langWrap.appendChild(langBar);
    } else {
      const tEl = langBar.querySelector(".op-v22-lang-title");
      const cEl = langBar.querySelector(".op-v22-lang-code");
      const fEl = langBar.querySelector(".op-v25-cur-flag");
      if (tEl && tEl.textContent !== langLabel) tEl.textContent = langLabel;
      if (cEl && cEl.textContent !== activeName) cEl.textContent = activeName;
      if (fEl && fEl.dataset.code !== code) { fEl.dataset.code = code; fEl.innerHTML = opV25FlagHtml(code); }
    }
    if (grid.parentElement && grid.nextSibling !== langWrap) {
      grid.parentElement.insertBefore(langWrap, grid.nextSibling);
    }
  }

  const OP_V28_TG_FALLBACK = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21.5 3.5 2.8 10.7c-.8.3-.8 1.4 0 1.7l4.7 1.6 1.8 5.6c.2.7 1.1.9 1.6.4l2.7-2.7 4.9 3.6c.6.4 1.5.1 1.7-.7L22.9 4.8c.2-.9-.6-1.6-1.4-1.3Z"/><path d="M8.5 14 21 4.5"/></svg>';

  function opV28FindTelegramBotItem(root) {
    if (!root) return null;
    const items = Array.from(root.querySelectorAll(".ant-menu-sub .ant-menu-item, .ant-menu-item"));
    return items.find((el) => {
      if (el.classList.contains("op-sider-salesbot-item") || el.classList.contains("op-v27-salesbot-norm")) return false;
      const t = (el.textContent || "").trim();
      return /^(telegram\s*bot|ربات\s*تلگرام)$/i.test(t);
    }) || null;
  }

  function opV27NormalizeSalesBot() {}

  function opV24CompactSiderGap(sider) {
    const box = sider.querySelector(".ant-layout-sider-children");
    if (!box) return;

    // 1) Keep VPN Sales Bot normalized 1:1 with Telegram Bot
    opV27NormalizeSalesBot(sider);
    const drawerBody = document.querySelector(".ant-drawer .ant-drawer-body");
    if (drawerBody) opV27NormalizeSalesBot(drawerBody);

    // 2) Clean vertical flow (NO space-between menu stretching!)
    sider.style.setProperty("padding-bottom", "0px", "important");
    box.style.setProperty("display", "flex", "important");
    box.style.setProperty("flex-direction", "column", "important");
    box.style.setProperty("justify-content", "flex-start", "important");
    box.style.setProperty("align-items", "stretch", "important");
    box.style.setProperty("overflow-y", "auto", "important");
    box.style.setProperty("overflow-x", "hidden", "important");
    box.style.setProperty("padding-bottom", "8px", "important");

    const trig = sider.querySelector(".ant-layout-sider-trigger");
    if (trig) trig.style.setProperty("display", "none", "important");

    // 3) Tag search wrapper so CSS gives crisp separation below top 4 icons (both expanded & collapsed)
    const cmdTrig = sider.querySelector(".sidebar-command-trigger");
    if (cmdTrig) {
      const wrap = cmdTrig.parentElement;
      if (wrap && wrap !== box && !wrap.classList.contains("sider-brand") && wrap.children.length <= 2 && !wrap.querySelector(".ant-menu")) {
        wrap.classList.add("op-v29-search-wrap");
      }
    }

    const menu = sider.querySelector(".ant-menu");
    const footer = sider.querySelector(".sider-footer");
    const actions = sider.querySelector(".op-sider-actions");

    // Reset all direct children to natural tight stack (flex: 0 0 auto)
    Array.from(box.children).forEach((ch) => {
      if (ch.classList.contains("sider-utility") || ch.classList.contains("ant-layout-sider-trigger")) {
        ch.style.setProperty("display", "none", "important");
        ch.style.setProperty("height", "0", "important");
        ch.style.setProperty("margin", "0", "important");
        return;
      }
      if (ch.classList.contains("op-sider-lang-wrap")) return;
      ch.classList.remove("op-v27-menu-flex-wrap");
      ch.style.setProperty("flex", "0 0 auto", "important");
      ch.style.setProperty("flex-grow", "0", "important");
      ch.style.setProperty("min-height", "0px", "important");
      ch.style.setProperty("height", "auto", "important");
    });

    if (menu) {
      let cur = menu;
      while (cur && cur !== box) {
        cur.style.setProperty("flex", "0 0 auto", "important");
        cur.style.setProperty("flex-grow", "0", "important");
        cur.style.setProperty("height", "auto", "important");
        cur.style.setProperty("min-height", "0px", "important");
        cur = cur.parentElement;
      }
      menu.style.setProperty("display", "block", "important");
      menu.style.setProperty("justify-content", "flex-start", "important");
      menu.style.setProperty("margin", "0px", "important");
      menu.style.setProperty("padding", "3px 8px 4px", "important");

      Array.from(menu.children).forEach((li) => {
        if (li.classList.contains("op-below-routing-wrap")) {
          li.style.display = li.children.length ? "" : "none";
          return;
        }
        const t = (li.textContent || "").trim();
        const hasIco = !!li.querySelector("svg, .anticon, img");
        if (!t && !hasIco) {
          li.style.setProperty("display", "none", "important");
          return;
        }
        if (/^(نودها|Nodes|تنظیمات پنل|Panel Settings)$/i.test(t)) {
          li.classList.add("op-v26-menu-sep");
        } else {
          li.classList.remove("op-v26-menu-sep");
        }
      });
    }

    if (footer) {
      footer.style.setProperty("flex", "0 0 auto", "important");
      footer.style.setProperty("margin-top", "6px", "important");
      footer.style.setProperty("margin-bottom", "6px", "important");
    }
    if (actions) {
      actions.style.setProperty("flex", "0 0 auto", "important");
      actions.style.setProperty("margin-top", "0px", "important");
      actions.style.setProperty("padding-top", "2px", "important");
    }

    if (!sider.dataset.opV29Events) {
      sider.dataset.opV29Events = "1";
      sider.addEventListener("click", (ev) => {
        if (ev.target && ev.target.closest(".ant-menu-submenu-title")) {
          setTimeout(() => opV27NormalizeSalesBot(sider), 40);
          setTimeout(() => opV27NormalizeSalesBot(sider), 200);
        }
      });
    }
  }

  function moveResellersBelowRouting(sider) {
    const menu = sider.querySelector(".ant-menu");
    if (!menu) return;
    let routingAnchor = null;
    for (const item of Array.from(menu.children)) {
      if (item.classList.contains("ant-menu-submenu") || item.classList.contains("op-below-routing-wrap")) continue;
      const txt = (item.textContent || "").trim();
      const linkEl = item.querySelector("a");
      const href = (linkEl && linkEl.getAttribute("href") ? linkEl.getAttribute("href") : "").toLowerCase();
      if (/مسیریابی|routing/i.test(txt) || href.includes("routing")) {
        routingAnchor = item;
        break;
      }
    }
    if (!routingAnchor || !routingAnchor.parentElement) return;

    const toMove = [];
    const seen = new Set();
    const addCandidate = (el) => {
      if (!el || seen.has(el)) return;
      if (el.closest(".op-sider-tile-grid, .ant-menu-sub, .ant-menu-submenu") || el.classList.contains("op-sider-salesbot-item")) return;
      if (el === routingAnchor || el.contains(routingAnchor)) return;
      seen.add(el);
      toMove.push(el);
    };
    document.querySelectorAll(".op-sider-resellers-nav").forEach(addCandidate);
    if (!toMove.length) return;

    let slot = sider.querySelector(".op-below-routing-wrap");
    if (!slot) {
      slot = document.createElement(routingAnchor.parentElement.tagName === "UL" ? "li" : "div");
      slot.className = "op-below-routing-wrap";
    }
    if (routingAnchor.nextSibling !== slot) {
      routingAnchor.parentElement.insertBefore(slot, routingAnchor.nextSibling);
    }
    for (const el of toMove) {
      el.classList.add("op-moved-top-nav");
      if (el.parentElement !== slot) slot.appendChild(el);
    }
  }

  /* ==================== MOBILE TOPBAR & DRAWER ==================== */
  function ensureMobileTopBar() {
    const hasPanel = !!(document.querySelector(".ant-layout-sider") || document.querySelector(".drawer-handle"));
    document.body.classList.toggle("op-m22-has-panel", hasPanel);

    let bar = document.getElementById("op-m22-topbar");
    if (!hasPanel) {
      if (bar) bar.remove();
      return;
    }

    const logoSrc = getBrandLogoSrc();
    if (!bar) {
      const logoHtml = logoSrc ? '<img class="op-m22-tb-logo" src="' + logoSrc + '" alt="Over-Panel">' : "";
      bar = document.createElement("div");
      bar.id = "op-m22-topbar";
      bar.innerHTML =
        '<button type="button" class="op-m22-tb-menu" aria-label="Menu">' + SVG.menu + '</button>' +
        '<div class="op-m22-tb-brand">' + logoHtml + '<span class="op-m22-tb-title">OVER-PANEL</span></div>' +
        '<div class="op-m22-tb-actions">' +
          '<button type="button" class="op-m22-tb-btn op-m22-tb-search" aria-label="Search">' + SVG.search + '</button>' +
          '<button type="button" class="op-m22-tb-btn op-m22-tb-theme" aria-label="Theme">' + SVG.palette + '</button>' +
        '</div>';
      const actionsBox = bar.querySelector(".op-m22-tb-actions");
      const supBtn = document.createElement("button");
      supBtn.type = "button";
      supBtn.className = "op-v22-sup-btn";
      supBtn.innerHTML = SVG.sup;
      supBtn.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); openSupportPage(); });
      actionsBox.appendChild(supBtn);
      enforceVisibleSupBtn(supBtn, 32, 2);

      bar.querySelector(".op-m22-tb-menu").addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); openMobileDrawer(); });
      bar.querySelector(".op-m22-tb-search").addEventListener("click", (e) => {
        e.preventDefault();
        const cmd = document.querySelector(".sidebar-command-trigger");
        if (cmd) cmd.click();
      });
      bar.querySelector(".op-m22-tb-theme").addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        if (window.__opV69ClickNav) { window.__opV69ClickNav("theme"); return; }
        const tb = document.querySelector(".op-sider-theme-btn") || document.querySelector("#theme-cycle, .sidebar-theme-cycle");
        if (tb) tb.click();
      });
      document.body.appendChild(bar);
    } else {
      enforceVisibleSupBtn(bar.querySelector(".op-v22-sup-btn"), 32, 2);
    }
  }

  function enhanceMobileDrawer() {
    const drawerBody = document.querySelector(".ant-drawer .ant-drawer-body");
    if (!drawerBody || !drawerBody.querySelector(".drawer-header")) return;

    const drawerRoot = drawerBody.closest(".ant-drawer");
    if (drawerRoot) drawerRoot.classList.add("op-m22-drawer");

    if (!drawerBody.querySelector(".op-m22-brand-card")) {
      const logoSrc = getBrandLogoSrc();
      const logoHtml = logoSrc ? '<img class="op-m22-brand-logo" src="' + logoSrc + '" alt="Over-Panel">' : "";
      const bc = document.createElement("div");
      bc.className = "op-m22-brand-card";
      bc.innerHTML = logoHtml + '<div><span class="op-m22-brand-title">OVER-PANEL</span><span class="op-m22-brand-sub">VIP XRAY SUITE</span></div>';
      drawerBody.insertBefore(bc, drawerBody.querySelector(".drawer-header"));
    }

    const hdrActions = drawerBody.querySelector(".drawer-header-actions");
    if (hdrActions) {
      let supBtn = hdrActions.querySelector(".op-v22-sup-btn");
      if (!supBtn) {
        supBtn = document.createElement("button");
        supBtn.type = "button";
        supBtn.className = "op-v22-sup-btn";
        supBtn.innerHTML = SVG.sup;
        supBtn.addEventListener("click", (e) => {
          e.preventDefault();
          e.stopPropagation();
          closeMobileDrawer();
          setTimeout(openSupportPage, 80);
        });
        hdrActions.appendChild(supBtn);
      }
      enforceVisibleSupBtn(supBtn, 32, 2);
    }

    const footer = drawerBody.querySelector(".drawer-footer");
    if (footer && !footer.querySelector(".op-v22-online-dot")) {
      const dot = document.createElement("span");
      dot.className = "op-v22-online-dot";
      footer.appendChild(dot);
    }

    if (!drawerBody.querySelector(".op-m22-tile-grid")) {
      const fa = isFaLang();
      const grid = document.createElement("div");
      grid.className = "op-m22-tile-grid";
      const tiles = [
        { cls: "op-m22-t-overtun", pill: "v6.0", icon: SVG.overtun, label: "Over-Tun", run: () => window.__opV69ClickNav && window.__opV69ClickNav("overtun") },
        { cls: "op-m22-t-domains", pill: "SSL", icon: SVG.domains, label: fa ? "دامنه و SSL" : "Domains & SSL", run: () => window.__opV69ClickNav && window.__opV69ClickNav("domains") },
        { cls: "op-m22-t-direct", pill: "Direct", icon: SVG.direct, label: fa ? "اتصال مستقیم" : "Direct Connect", run: () => window.__opV69ClickNav && window.__opV69ClickNav("direct") },
        { cls: "op-m22-t-theme no-pill", pill: "", icon: SVG.tileTheme, label: fa ? "تم پنل" : "Panel Theme", run: () => window.__opV69ClickNav && window.__opV69ClickNav("theme") },
        { cls: "op-m22-t-tg no-pill", pill: "", icon: SVG.tg, label: fa ? "پشتیبانی تلگرام" : "Telegram", run: () => window.__opV69ClickNav && window.__opV69ClickNav("telegram") },
        { cls: "op-m22-t-logout no-pill", pill: "", icon: SVG.logout, label: fa ? "خروج" : "Logout", run: () => window.__opV69ClickNav && window.__opV69ClickNav("logout") }
      ];
      tiles.forEach((item) => {
        const pillHtml = item.pill ? '<span class="op-m22-tile-pill">' + item.pill + '</span>' : "";
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "op-m22-tile " + item.cls;
        btn.innerHTML = pillHtml + '<span>' + item.icon + '</span><span class="op-m22-tile-lbl">' + item.label + '</span>';
        btn.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); closeMobileDrawer(); setTimeout(item.run, 80); });
        grid.appendChild(btn);
      });
      drawerBody.appendChild(grid);

      const lb = document.createElement("div");
      lb.className = "op-m22-lang-bar";
      lb.innerHTML =
        '<span style="display:inline-flex;align-items:center;gap:6px;">' + SVG.globe + '<span>' + (fa ? "تغییر زبان" : "Language") + '</span></span>' +
        '<span style="color:#f7d273;font-weight:800;">' + getCurrentLangCode() + '</span>';
      lb.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); openLangMenu(lb); });
      drawerBody.appendChild(lb);
    }
    /* V69_DRAWER_HOOK */ if (window.__opV69CleanMobileDrawer) { window.__opV69CleanMobileDrawer(drawerBody); setTimeout(() => window.__opV69CleanMobileDrawer(drawerBody), 80); setTimeout(() => window.__opV69CleanMobileDrawer(drawerBody), 260); }
  }

  /* ==================== PRO COMPACT DASHBOARD ==================== */
  function enhanceDashboardPage() {
    const onDash = isDashboardRoute();
    document.body.classList.toggle("op-m22-is-dashboard", onDash);
    if (!onDash) return;

    const main = document.querySelector("main, .ant-layout-content");
    if (!main || main.querySelector(".op-m22-kpi-grid")) return;

    const kpiPatterns = [/\bCPU\b|پردازنده/i, /\bRAM\b|حافظه/i, /\bSWAP\b|سواپ/i, /\bDisk\b|\bStorage\b|ذخیره‌سازی|دیسک/i];
    for (const box of Array.from(main.querySelectorAll("div, section"))) {
      if (box.classList.contains("op-m22-kpi-grid")) break;
      const kids = Array.from(box.children).filter((c) => c.tagName === "DIV" || c.tagName === "SECTION");
      if (kids.length < 3 || kids.length > 4) continue;
      let m = 0;
      for (const k of kids) {
        const t = (k.textContent || "").trim();
        if (t.length > 0 && t.length < 280 && kpiPatterns.some((re) => re.test(t))) m++;
      }
      if (m >= 3) {
        box.classList.add("op-m22-kpi-grid");
        kids.forEach((kid, idx) => {
          const card = kid.classList.contains("ant-card") ? kid : kid.querySelector(".ant-card") || kid;
          card.classList.add("op-m22-kpi-card", "op-m22-kpi-" + ((idx % 4) + 1));
        });
        break;
      }
    }
  }

  /* ==================== RELIABLE AUTO-REFRESH (INBOUNDS & CLIENTS) ==================== */
  function readArConfig() {
    let enabled = false;
    let sec = 10;
    try {
      enabled = localStorage.getItem(AR_ENABLED_KEY) === "1";
      const saved = parseInt(localStorage.getItem(AR_SEC_KEY) || "10", 10);
      if ([5, 10, 30, 60].includes(saved)) sec = saved;
    } catch (_) {}
    return { enabled, sec };
  }

  function saveArConfig(enabled, sec) {
    try {
      localStorage.setItem(AR_ENABLED_KEY, enabled ? "1" : "0");
      localStorage.setItem(AR_SEC_KEY, String(sec));
    } catch (_) {}
  }

  function isElActuallyVisible(el) {
    if (!el) return false;
    const cs = getComputedStyle(el);
    return cs.display !== "none" && cs.visibility !== "hidden" && cs.opacity !== "0" && el.offsetWidth > 0 && el.offsetHeight > 0;
  }

  function isUserBusyInteracting() {
    if (document.hidden) return true;
    const modals = document.querySelectorAll(".ant-modal-wrap, .ant-drawer-open");
    for (const m of modals) {
      if (isElActuallyVisible(m)) return true;
    }
    const act = document.activeElement;
    if (act && /^(INPUT|TEXTAREA|SELECT)$/.test(act.tagName)) return true;
    return false;
  }

  function triggerInboundsRefresh(manual) {
    if (!isInboundsOrClientsRoute()) return;
    if (!manual && isUserBusyInteracting()) return;

    const icon = document.querySelector("#op-ar-widget .op-ar-icon");
    if (icon) {
      icon.classList.remove("is-spinning");
      void icon.offsetWidth;
      icon.classList.add("is-spinning");
    }

    const beforeResCount = (performance && performance.getEntriesByType) ? performance.getEntriesByType("resource").length : 0;

    try {
      if (window.__ovOnlineSync && typeof window.__ovOnlineSync.refresh === "function") {
        window.__ovOnlineSync.refresh();
      }
    } catch (_) {}
    try {
      fetch("/__ov_onlines?t=" + Date.now(), { cache: "no-store" }).catch(() => {});
    } catch (_) {}

    const main = document.querySelector("main, .ant-layout-content");
    let clickedNative = false;
    if (main) {
      const btns = Array.from(main.querySelectorAll("button"));
      const nativeRefresh = btns.find((b) => {
        if (b.closest("#op-ar-widget, .ant-modal")) return false;
        const txt = (b.textContent || "").trim();
        const aria = ((b.getAttribute("aria-label") || "") + " " + (b.getAttribute("title") || "")).trim();
        if (/^(آپدیت|بروزرسانی|به‌روزرسانی|تازه‌سازی|refresh|reload|update)$/i.test(txt)) return true;
        if (/refresh|reload|بروزرسانی|آپدیت/i.test(aria)) return true;
        if (!txt && b.querySelector(".anticon-reload, .anticon-sync")) return true;
        return false;
      });
      if (nativeRefresh) {
        if (!window.__opV67OverlayOpen || !window.__opV67OverlayOpen()) { nativeRefresh.click(); }
        clickedNative = true;
      }
    }

    try {
      window.dispatchEvent(new Event("focus"));
      window.dispatchEvent(new Event("online"));
      document.dispatchEvent(new Event("visibilitychange"));
    } catch (_) {}

    if (manual && !clickedNative) {
      setTimeout(() => {
        if (!isInboundsOrClientsRoute()) return;
        let fetchedApi = false;
        try {
          const entries = performance.getEntriesByType("resource").slice(beforeResCount);
          fetchedApi = entries.some((e) => /\/api\/|\/panel\/api\//i.test(e.name));
        } catch (_) {}
        if (!fetchedApi) {
          window.location.reload();
        }
      }, 380);
    }
  }

  function syncAutoRefreshTimer() {
    if (autoRefreshTimer) {
      clearInterval(autoRefreshTimer);
      autoRefreshTimer = null;
    }
    const { enabled, sec } = readArConfig();
    if (enabled && isInboundsOrClientsRoute()) {
      autoRefreshTimer = setInterval(() => { if (window.__opV67OverlayOpen && window.__opV67OverlayOpen()) return; triggerInboundsRefresh(false); }, sec * 1000);
    }
  }

  function getOrCreateArPortal() {
    let pop = document.getElementById("op-ar-portal-pop");
    if (pop) return pop;
    const { enabled, sec } = readArConfig();
    const fa = isFaLang();
    const intBtnsHtml = [5, 10, 30, 60].map((v) => {
      const sel = v === sec ? " is-sel" : "";
      return '<div role="button" tabindex="0" class="op-arp-opt' + sel + '" data-sec="' + v + '">' + v + 's</div>';
    }).join("");

    pop = document.createElement("div");
    pop.id = "op-ar-portal-pop";
    pop.dir = fa ? "rtl" : "ltr";
    pop.innerHTML =
      '<div class="op-arp-row">' +
        '<span class="op-arp-title">' + (fa ? "رفرش خودکار" : "Auto-refresh") + '</span>' +
        '<div role="switch" tabindex="0" class="op-arp-switch' + (enabled ? " is-on" : "") + '"></div>' +
      '</div>' +
      '<div class="op-arp-row op-arp-sub">' +
        '<span class="op-arp-int-lbl">' + (fa ? "بازه زمانی" : "Interval") + '</span>' +
        '<span class="op-arp-cur-lbl">' + sec + 's</span>' +
      '</div>' +
      '<div class="op-arp-grid">' + intBtnsHtml + '</div>';

    pop.querySelector(".op-arp-switch").addEventListener("click", (e) => {
      e.preventDefault(); e.stopPropagation();
      const cfg = readArConfig();
      saveArConfig(!cfg.enabled, cfg.sec);
      syncArVisuals();
      syncAutoRefreshTimer();
      if (!cfg.enabled) triggerInboundsRefresh(false);
    });
    pop.querySelectorAll(".op-arp-opt").forEach((opt) => {
      opt.addEventListener("click", (e) => {
        e.preventDefault(); e.stopPropagation();
        const cfg = readArConfig();
        saveArConfig(cfg.enabled, parseInt(opt.dataset.sec || "10", 10));
        syncArVisuals();
        syncAutoRefreshTimer();
      });
    });
    document.body.appendChild(pop);

    if (!window.__opV22ArDocHook) {
      window.__opV22ArDocHook = true;
      document.addEventListener("click", (ev) => {
        const pEl = document.getElementById("op-ar-portal-pop");
        const wEl = document.getElementById("op-ar-widget");
        if (!pEl || !pEl.classList.contains("is-open")) return;
        if (pEl.contains(ev.target) || (wEl && wEl.contains(ev.target))) return;
        pEl.classList.remove("is-open");
      });
    }
    return pop;
  }

  function syncArVisuals() {
    const { enabled, sec } = readArConfig();
    const fa = isFaLang();
    const wrap = document.getElementById("op-ar-widget");
    if (wrap) {
      wrap.classList.toggle("is-active", enabled);
      const secTag = wrap.querySelector(".op-ar-sec-tag");
      if (secTag) secTag.textContent = sec + "s";
    }
    const pop = document.getElementById("op-ar-portal-pop");
    if (pop) {
      pop.dir = fa ? "rtl" : "ltr";
      const t = pop.querySelector(".op-arp-title");
      const il = pop.querySelector(".op-arp-int-lbl");
      const cl = pop.querySelector(".op-arp-cur-lbl");
      const sw = pop.querySelector(".op-arp-switch");
      if (t) t.textContent = fa ? "رفرش خودکار" : "Auto-refresh";
      if (il) il.textContent = fa ? "بازه زمانی" : "Interval";
      if (cl) cl.textContent = sec + "s";
      if (sw) sw.classList.toggle("is-on", enabled);
      pop.querySelectorAll(".op-arp-opt").forEach((x) => x.classList.toggle("is-sel", parseInt(x.dataset.sec || "0", 10) === sec));
    }
  }

  function positionArPortal() {
    const wrap = document.getElementById("op-ar-widget");
    const pop = document.getElementById("op-ar-portal-pop");
    if (!wrap || !pop) return;
    const r = wrap.getBoundingClientRect();
    const popW = Math.min(228, window.innerWidth - 20);
    const popH = pop.offsetHeight || 118;
    const left = Math.max(10, Math.min(r.right - popW, window.innerWidth - popW - 10));
    let top = r.bottom + 8;
    if (top + popH > window.innerHeight - 10) top = Math.max(10, r.top - popH - 8);
    pop.style.left = Math.round(left) + "px";
    pop.style.top = Math.round(top) + "px";
  }

  function findPrimaryActionToolbar(main) {
    const mainRect = main.getBoundingClientRect();
    if (!mainRect.width) return null;
    const btns = Array.from(main.querySelectorAll("button, a.ant-btn"));
    const addBtn = btns.find((b) => {
      if (b.closest("#op-ar-widget, .ant-modal, .ant-table")) return false;
      return /(افزودن\s*(کلاینت|ورودی)|add\s*(client|inbound))/i.test((b.textContent || "").trim());
    });
    if (addBtn) {
      let cur = addBtn.parentElement;
      let best = null;
      while (cur && cur !== main && cur !== document.body) {
        if (cur.querySelector(".ant-table, table")) break;
        const r = cur.getBoundingClientRect();
        if (r.width >= mainRect.width * 0.60 && r.height >= 36 && r.height <= 96) best = cur;
        cur = cur.parentElement;
      }
      if (best) return { bar: best, addBtn };
      if (addBtn.parentElement && addBtn.parentElement !== main) return { bar: addBtn.parentElement, addBtn };
    }
    return null;
  }

  function ensureAutoRefreshWidget() {
    const onRoute = isInboundsOrClientsRoute();
    const existing = document.getElementById("op-ar-widget");
    const main = document.querySelector("main, .ant-layout-content");

    if (main && main.dataset.opBarScanPath !== window.location.pathname) {
      main.dataset.opBarScanPath = window.location.pathname;
      for (const el of main.querySelectorAll("div, section")) {
        if (el.classList.contains("op-v22-detected-bar") || el.closest(".ant-table, table, .ant-modal")) continue;
        const txt = (el.textContent || "").trim();
        if (txt.length > 25 && txt.length < 360 && ((txt.includes("باز کردن همه") && txt.includes("بستن همه")) || (txt.includes("Expand All") && txt.includes("Collapse All")))) {
          if (!el.querySelector("table, .ant-table, .ant-card-head")) el.classList.add("op-v22-detected-bar");
        }
      }
    }

    if (!onRoute) {
      document.body.classList.add("op-v22-hide-inb-bars");
      if (existing) existing.remove();
      const pEl = document.getElementById("op-ar-portal-pop");
      if (pEl) pEl.classList.remove("is-open");
      syncAutoRefreshTimer();
      return;
    }

    if (!main) return;
    const target = findPrimaryActionToolbar(main);
    const isLoading = !target || !!main.querySelector(".ant-spin-spinning");
    document.body.classList.toggle("op-v22-hide-inb-bars", isLoading);
    if (!target || !target.bar) {
      if (existing) existing.remove();
      return;
    }

    const { bar, addBtn } = target;
    bar.classList.add("op-ar-host-bar");
    const { enabled, sec } = readArConfig();
    const fa = isFaLang();

    let wrap = existing;
    if (!wrap) {
      wrap = document.createElement("div");
      wrap.id = "op-ar-widget";
      wrap.className = "op-ar-wrap" + (enabled ? " is-active" : "");
      wrap.innerHTML =
        '<span role="button" tabindex="0" class="op-ar-btn" title="' + (fa ? "رفرش لیست" : "Refresh") + '">' +
          '<span class="op-ar-icon">' + SVG.refresh + '</span>' +
          '<span class="op-ar-dot"></span>' +
          '<span class="op-ar-sec-tag">' + sec + 's</span>' +
        '</span>' +
        '<span role="button" tabindex="0" class="op-ar-chev" title="' + (fa ? "تنظیم رفرش خودکار" : "Auto-refresh settings") + '">' +
          SVG.chevDown +
        '</span>';
      wrap.querySelector(".op-ar-btn").addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); triggerInboundsRefresh(true); });
      wrap.querySelector(".op-ar-chev").addEventListener("click", (e) => {
        e.preventDefault(); e.stopPropagation();
        const pop = getOrCreateArPortal();
        syncArVisuals();
        const willOpen = !pop.classList.contains("is-open");
        pop.classList.toggle("is-open", willOpen);
        if (willOpen) positionArPortal();
      });
    }

    const barRect = bar.getBoundingClientRect();
    let pinLeft = false;
    if (addBtn && barRect.width > 0) {
      const addRect = addBtn.getBoundingClientRect();
      pinLeft = (addRect.left + addRect.width / 2) > (barRect.left + barRect.width / 2);
    }
    wrap.classList.toggle("op-ar-pinned-right", !pinLeft);
    wrap.classList.toggle("op-ar-pinned-left", pinLeft);
    if (wrap.parentElement !== bar) bar.appendChild(wrap);

    syncArVisuals();
    syncAutoRefreshTimer();
  }

  /* ==================== SINGLE CLEAN SCHEDULER ==================== */
  let timer = null;
  let isApplying = false;
  let lastPath = window.location.pathname;

  function runAll() {
    if (isApplying || (window.__opV67ModalOpen && window.__opV67ModalOpen())) return;
    isApplying = true;
    try {
      ensureViewport();
      injectStyle();
      document.body.classList.toggle("op-ui-fa", isFaLang());
      const sider = document.querySelector(".ant-layout-sider");
      if (sider) {
        if (sider.dataset.opV22Init !== "1") {
          cleanHeaderAndMenu(sider);
          sider.dataset.opV22Init = "1";
        }
        applyDesktopToolbar(sider);
        enhanceVersionBar(sider);
        layoutBottomTilesAndLang(sider);
        moveResellersBelowRouting(sider);
        opV24CompactSiderGap(sider);
      }
      ensureMobileTopBar();
      enhanceMobileDrawer();
      enhanceDashboardPage();
      ensureAutoRefreshWidget();
    } finally {
      isApplying = false;
    }
  }

  function schedule(fast) {
    if (isApplying) return;
    if (timer) {
      if (!fast) return;
      clearTimeout(timer);
    }
    timer = setTimeout(() => {
      timer = null;
      if (window.location.pathname !== lastPath) {
        lastPath = window.location.pathname;
        closeInlineSupportPage();
        const sider = document.querySelector(".ant-layout-sider");
        if (sider && !sider.querySelector(".op-v22-tile-grid, .op-v22-brand-card")) delete sider.dataset.opV22Init;
      }
      requestAnimationFrame(runAll);
    }, fast ? 45 : 480);
  }

  const origPush = history.pushState;
  history.pushState = function () {
    const r = origPush.apply(this, arguments);
    closeInlineSupportPage();
    document.body.classList.add("op-v22-hide-inb-bars");
    schedule(true);
    return r;
  };
  const origRep = history.replaceState;
  history.replaceState = function () {
    const r = origRep.apply(this, arguments);
    schedule(true);
    return r;
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => schedule(true), { once: true });
  } else {
    schedule(true);
  }
  window.addEventListener("load", () => schedule(true));
  window.addEventListener("resize", () => schedule(false));
  window.addEventListener("popstate", () => {
    closeInlineSupportPage();
    document.body.classList.add("op-v22-hide-inb-bars");
    schedule(true);
  });
  setTimeout(() => schedule(true), 350);
  setTimeout(() => schedule(false), 1200);

  const obs = new MutationObserver((mutations) => {
    if (isApplying) return;
    const relevant = mutations.some((m) => {
      const t = m.target;
      if (!t || t.nodeType !== 1) return false;
      if (t.closest("#op-ar-widget, #op-ar-portal-pop, #op-v22-lang-menu, #op-v22-sup-page, #op-m22-topbar, .op-v22-collapsed-grid, .op-v22-lang-bar, .op-v23-lang-drawer, table, .ant-table, .uplot, canvas, svg, .ant-tooltip, .ant-popover")) {
        return false;
      }
      return true;
    });
    if (relevant) schedule(false);
  });
  obs.observe(document.body || document.documentElement, { childList: true, subtree: true });
})();
/* === OP_UI_SUITE_V22_END === */
/* === OP_V24_POLISH_CSS_START === */
(function(){
  if(document.getElementById("ov-v24-polish-style")) return;
  var s=document.createElement("style"); s.id="ov-v24-polish-style";
  s.textContent = `
    #op-v23-toast{position:fixed!important;bottom:22px!important;left:50%!important;transform:translate(-50%,16px)!important;opacity:0!important;pointer-events:none!important;padding:9px 18px!important;border-radius:999px!important;background:rgba(12,18,32,.96)!important;border:1px solid rgba(52,211,153,.58)!important;color:#6ee7b7!important;font-size:12.5px!important;font-weight:700!important;box-shadow:0 12px 28px rgba(0,0,0,.58)!important;z-index:99999!important;transition:opacity .16s,transform .16s!important}
    #op-v23-toast.is-show{opacity:1!important;transform:translate(-50%,0)!important}

    /* 1) ZERO-GAP SIDEBAR LOCK (EXPANDED + COLLAPSED) */
    html body aside.ant-layout-sider .ant-layout-sider-children{display:flex!important;flex-direction:column!important;justify-content:flex-start!important;align-items:stretch!important}
    html body aside.ant-layout-sider .ant-layout-sider-children > *,
    html body aside.ant-layout-sider .sider-nav,
    html body aside.ant-layout-sider .sider-body,
    html body aside.ant-layout-sider .sider-scroll,
    html body aside.ant-layout-sider .ant-menu-root,
    html body aside.ant-layout-sider .op-clean-menu-host,
    html body aside.ant-layout-sider .sider-footer,
    html body aside.ant-layout-sider .op-sider-actions{flex:0 0 auto!important;flex-grow:0!important;min-height:0!important;height:auto!important;margin-top:0!important;margin-bottom:0!important}
    html body aside.ant-layout-sider .sider-footer{margin-top:4px!important;padding:0 8px!important}
    html body aside.ant-layout-sider .op-version-bar-enhanced{margin:2px 2px 3px!important;padding:6px 4px 2px!important}
    html body aside.ant-layout-sider .op-sider-lang-wrap{display:block!important;position:fixed!important;left:-9999px!important;top:0!important;width:1px!important;height:1px!important;opacity:0!important;overflow:hidden!important;pointer-events:none!important}

    /* 2) PRO 2-COLUMN LANGUAGE PICKER (INSIDE SIDEBAR — NO BROKEN FLAGS) */
    .op-v23-lang-drawer{display:none!important;flex-direction:column!important;margin:4px 9px 5px!important;padding:7px!important;border-radius:13px!important;background:linear-gradient(180deg,rgba(17,24,39,.98) 0%,rgba(11,16,28,.98) 100%)!important;border:1px solid rgba(245,196,81,.38)!important;box-shadow:inset 0 1px 0 rgba(255,255,255,.08),0 12px 26px rgba(0,0,0,.48)!important;box-sizing:border-box!important}
    .op-v23-lang-drawer.is-open{display:flex!important}
    html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-v23-lang-drawer,
    html body aside.ant-layout-sider.op-is-collapsed .op-v23-lang-drawer{display:none!important}
    .op-ld-hd{display:flex!important;align-items:center!important;justify-content:space-between!important;padding:2px 4px 7px!important;margin-bottom:6px!important;border-bottom:1px solid rgba(255,255,255,.08)!important;font-size:10.5px!important;font-weight:700!important;color:#f7d273!important}
    .op-ld-hd b{background:rgba(245,196,81,.16)!important;border:1px solid rgba(245,196,81,.32)!important;padding:1px 6px!important;border-radius:999px!important;font-size:9.5px!important}
    .op-ld-grid{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:5px!important;max-height:190px!important;overflow-y:auto!important;scrollbar-width:none!important}
    .op-ld-grid::-webkit-scrollbar{display:none!important}
    .op-ld-pill{display:flex!important;align-items:center!important;gap:5px!important;padding:5px 6px!important;border-radius:9px!important;background:rgba(255,255,255,.045)!important;border:1px solid rgba(255,255,255,.08)!important;color:#e2e8f0!important;cursor:pointer!important;user-select:none!important;min-width:0!important;transition:background .15s,border-color .15s,transform .12s!important}
    .op-ld-pill:hover{background:rgba(245,196,81,.15)!important;border-color:rgba(245,196,81,.44)!important;color:#fff!important;transform:translateY(-1px)!important}
    .op-ld-pill.act{background:linear-gradient(135deg,rgba(16,185,129,.22),rgba(245,196,81,.12))!important;border-color:rgba(52,211,153,.55)!important;color:#6ee7b7!important}
    .op-ld-code{display:inline-flex!important;align-items:center!important;justify-content:center!important;width:22px!important;height:18px!important;border-radius:5px!important;background:rgba(245,196,81,.14)!important;border:1px solid rgba(245,196,81,.32)!important;color:#f7d273!important;font-size:9px!important;font-weight:800!important;flex-shrink:0!important;letter-spacing:.3px!important}
    .op-ld-pill.act .op-ld-code{background:rgba(52,211,153,.20)!important;border-color:rgba(52,211,153,.50)!important;color:#6ee7b7!important}
    .op-ld-name{font-size:10.5px!important;font-weight:600!important;white-space:nowrap!important;overflow:hidden!important;text-overflow:ellipsis!important;flex:1 1 auto!important;min-width:0!important}
    .op-ld-chk{font-size:10.5px!important;font-weight:800!important;color:#6ee7b7!important;flex-shrink:0!important}

    /* 3) LUXURY VIP 2x2 SUPPORT PAGE */
    #op-v22-sup-page.op-sup24-vip{width:100%!important;max-width:960px!important;margin:8px auto 36px!important;color:#f1f5f9!important}
    .op-s24-hero{position:relative!important;overflow:hidden!important;padding:24px 26px!important;border-radius:22px!important;background:radial-gradient(circle at 12% 0%,rgba(244,63,94,.24),transparent 46%),radial-gradient(circle at 90% 100%,rgba(245,196,81,.18),transparent 50%),linear-gradient(155deg,#1d263b 0%,#101625 100%)!important;border:1px solid rgba(251,113,133,.36)!important;box-shadow:0 20px 48px rgba(0,0,0,.42),inset 0 1px 0 rgba(255,255,255,.10)!important;margin-bottom:18px!important}
    .op-s24-htop{display:flex!important;flex-wrap:wrap!important;align-items:center!important;justify-content:space-between!important;gap:10px!important;margin-bottom:18px!important}
    .op-s24-badge{display:inline-flex!important;align-items:center!important;gap:7px!important;padding:5px 13px!important;border-radius:999px!important;background:rgba(244,63,94,.16)!important;border:1px solid rgba(251,113,133,.48)!important;color:#fda4af!important;font-size:11px!important;font-weight:800!important;letter-spacing:.7px!important}
    .op-s24-back{display:inline-flex!important;align-items:center!important;height:36px!important;padding:0 16px!important;border-radius:11px!important;background:rgba(245,196,81,.15)!important;border:1px solid rgba(245,196,81,.48)!important;color:#f7d273!important;font-size:12.5px!important;font-weight:700!important;cursor:pointer!important;transition:background .15s,transform .12s!important}
    .op-s24-back:hover{background:rgba(245,196,81,.26)!important;transform:translateY(-1px)!important}
    .op-s24-hbody{display:flex!important;flex-wrap:wrap!important;align-items:center!important;gap:18px!important}
    .op-s24-emblem{width:70px!important;height:70px!important;border-radius:20px!important;display:flex!important;align-items:center!important;justify-content:center!important;background:radial-gradient(circle at 30% 25%,rgba(245,196,81,.22),rgba(15,23,42,.85))!important;border:1px solid rgba(245,196,81,.42)!important;box-shadow:0 8px 24px rgba(245,196,81,.16)!important;flex-shrink:0!important}
    .op-s24-emblem img{width:46px!important;height:46px!important;border-radius:50%!important;object-fit:contain!important}
    .op-s24-htext{flex:1 1 280px!important}
    .op-s24-ttl{margin:0 0 7px!important;font-size:21px!important;font-weight:800!important;color:#fff!important}
    .op-s24-sub{margin:0 0 13px!important;font-size:13px!important;line-height:1.7!important;color:rgba(226,232,240,.82)!important;max-width:680px!important}
    .op-s24-pills{display:flex!important;flex-wrap:wrap!important;gap:8px!important}
    .op-s24-pill,.op-s24-tg{display:inline-flex!important;align-items:center!important;gap:6px!important;padding:5px 12px!important;border-radius:999px!important;font-size:11.5px!important;font-weight:700!important;background:rgba(255,255,255,.06)!important;border:1px solid rgba(255,255,255,.12)!important;color:#e2e8f0!important;text-decoration:none!important}
    .op-s24-pill.ok{background:rgba(16,185,129,.14)!important;border-color:rgba(52,211,153,.40)!important;color:#6ee7b7!important}
    .op-s24-tg{background:rgba(56,189,248,.16)!important;border-color:rgba(56,189,248,.46)!important;color:#7dd3fc!important}
    .op-s24-grid{display:grid!important;grid-template-columns:repeat(2,minmax(0,1fr))!important;gap:16px!important}
    @media (max-width:720px){.op-s24-grid{grid-template-columns:1fr!important}}
    .op-s24-card{position:relative!important;overflow:hidden!important;padding:18px 20px!important;border-radius:18px!important;background:radial-gradient(circle at 90% 10%,var(--cg,rgba(245,196,81,.12)),transparent 55%),linear-gradient(160deg,rgba(26,36,56,.94) 0%,rgba(13,19,31,.98) 100%)!important;border:1px solid var(--cd,rgba(255,255,255,.12))!important;box-shadow:0 12px 30px rgba(0,0,0,.32),inset 0 1px 0 rgba(255,255,255,.07)!important;display:flex!important;flex-direction:column!important;gap:14px!important;transition:transform .18s ease,box-shadow .18s ease!important}
    .op-s24-card:hover{transform:translateY(-3px)!important;box-shadow:0 18px 38px rgba(0,0,0,.44)!important}
    .op-s24-card::before{content:""!important;position:absolute!important;top:0!important;left:14%!important;right:14%!important;height:2.5px!important;background:linear-gradient(90deg,transparent,var(--cc,#f5c451),transparent)!important}
    .op-s24-ctop{display:flex!important;align-items:center!important;justify-content:space-between!important;gap:10px!important}
    .op-s24-cl{display:flex!important;align-items:center!important;gap:12px!important}
    .op-s24-ico{width:44px!important;height:44px!important;border-radius:13px!important;display:inline-flex!important;align-items:center!important;justify-content:center!important;background:var(--cb)!important;border:1px solid var(--cd)!important;box-shadow:0 0 18px var(--cg)!important;flex-shrink:0!important}
    .op-s24-cn{font-size:15.5px!important;font-weight:800!important;color:#fff!important}
    .op-s24-cs{font-size:11.5px!important;font-weight:700!important;color:var(--cc)!important}
    .op-s24-net{padding:4px 10px!important;border-radius:999px!important;font-size:10.5px!important;font-weight:700!important;background:var(--cb)!important;border:1px solid var(--cd)!important;color:var(--cc)!important;direction:ltr!important}
    .op-s24-addr-wrap{padding:10px 12px!important;border-radius:11px!important;background:rgba(7,11,20,.80)!important;border:1px solid rgba(255,255,255,.08)!important;cursor:pointer!important;transition:border-color .15s!important}
    .op-s24-addr-wrap:hover{border-color:var(--cd)!important}
    .op-s24-addr{display:block!important;color:#e2e8f0!important;font-family:ui-monospace,SFMono-Regular,Menlo,monospace!important;font-size:11.5px!important;line-height:1.5!important;word-break:break-all!important;direction:ltr!important;text-align:left!important}
    .op-s24-acts{display:flex!important;gap:9px!important}
    .op-s24-copy{flex:1 1 auto!important;height:37px!important;border-radius:11px!important;display:inline-flex!important;align-items:center!important;justify-content:center!important;gap:7px!important;background:var(--cb)!important;border:1px solid var(--cd)!important;color:#fff!important;font-size:12.5px!important;font-weight:700!important;cursor:pointer!important;transition:filter .15s!important}
    .op-s24-copy:hover{filter:brightness(1.16)!important}
    .op-s24-copy.ok{background:rgba(16,185,129,.26)!important;border-color:rgba(52,211,153,.65)!important;color:#6ee7b7!important}
    .op-s24-qr{width:74px!important;height:37px!important;border-radius:11px!important;display:inline-flex!important;align-items:center!important;justify-content:center!important;gap:5px!important;background:rgba(255,255,255,.06)!important;border:1px solid rgba(255,255,255,.15)!important;color:#f7d273!important;font-size:12px!important;font-weight:800!important;cursor:pointer!important;transition:background .15s,border-color .15s!important}
    .op-s24-qr:hover{background:rgba(245,196,81,.16)!important;border-color:rgba(245,196,81,.50)!important}
    .op-s24-foot{margin-top:18px!important;text-align:center!important;font-size:12px!important;color:rgba(226,232,240,.68)!important}

    /* 4) CRISP QR MODAL */
    #op-v23-qrm{position:fixed!important;inset:0!important;background:rgba(5,9,17,.80)!important;backdrop-filter:blur(10px)!important;display:flex!important;align-items:center!important;justify-content:center!important;padding:16px!important;z-index:99998!important}
    .op-qrm-box{width:100%!important;max-width:356px!important;padding:20px!important;border-radius:20px!important;background:linear-gradient(165deg,#1d263b 0%,#0f1524 100%)!important;border:1px solid var(--cd,rgba(245,196,81,.45))!important;box-shadow:0 24px 56px rgba(0,0,0,.72)!important;display:flex!important;flex-direction:column!important;gap:12px!important;color:#f1f5f9!important}
    .op-qrm-top{display:flex!important;align-items:center!important;justify-content:space-between!important;gap:10px!important}
    .op-qrm-title{display:flex!important;align-items:center!important;gap:10px!important}
    .op-qrm-ico{width:38px!important;height:38px!important;border-radius:11px!important;display:inline-flex!important;align-items:center!important;justify-content:center!important;background:var(--cb)!important;border:1px solid var(--cd)!important}
    .op-qrm-name{font-size:14px!important;font-weight:800!important;color:#fff!important}
    .op-qrm-net{font-size:11px!important;font-weight:700!important;color:var(--cc)!important;direction:ltr!important}
    .op-qrm-x{width:30px!important;height:30px!important;border-radius:9px!important;display:inline-flex!important;align-items:center!important;justify-content:center!important;background:rgba(255,255,255,.08)!important;cursor:pointer!important;font-size:18px!important;color:#e2e8f0!important}
    .op-qrm-imgbox{background:#ffffff!important;padding:14px!important;border-radius:16px!important;display:flex!important;justify-content:center!important;align-items:center!important;box-shadow:0 8px 24px rgba(0,0,0,.28)!important}
    .op-qrm-img{width:220px!important;height:220px!important;object-fit:contain!important;display:block!important;image-rendering:pixelated!important}
    .op-qrm-hint{text-align:center!important;font-size:11.5px!important;color:rgba(226,232,240,.72)!important}
    .op-qrm-code{padding:9px 11px!important;border-radius:10px!important;background:rgba(7,11,20,.82)!important;border:1px solid rgba(255,255,255,.08)!important;font-size:11px!important;word-break:break-all!important;direction:ltr!important;text-align:center!important;color:#e2e8f0!important}
    .op-qrm-btn{height:38px!important;border-radius:11px!important;display:flex!important;align-items:center!important;justify-content:center!important;gap:7px!important;background:var(--cb,rgba(245,196,81,.18))!important;border:1px solid var(--cd,rgba(245,196,81,.52))!important;color:#fff!important;font-size:12.5px!important;font-weight:700!important;cursor:pointer!important}
  `;
  document.head.appendChild(s);
})();
/* === OP_V24_POLISH_CSS_END === */
/* === OP_V25_FINAL_CSS_START === */
(function(){
  if(document.getElementById("ov-v25-final-style")) return;
  var s=document.createElement("style"); s.id="ov-v25-final-style";
  s.textContent = `
    /* 1) ZERO-FLICKER PURE-CSS HEART BUTTON (EXPANDED + COLLAPSED) */
    html body aside.ant-layout-sider .sider-brand .brand-actions .op-v22-sup-btn.op-v25-heart-exp {
      display: inline-flex !important; visibility: visible !important; opacity: 1 !important;
      pointer-events: auto !important; order: 3 !important;
      width: 30px !important; height: 30px !important; min-width: 30px !important; min-height: 30px !important;
      align-items: center !important; justify-content: center !important;
      padding: 0 !important; margin: 0 !important; border-radius: 9px !important; flex-shrink: 0 !important;
      background: rgba(244, 63, 94, 0.16) !important; border: 1px solid rgba(251, 113, 133, 0.48) !important;
      color: #fb7185 !important; cursor: pointer !important; transition: background .15s, border-color .15s !important;
    }
    html body aside.ant-layout-sider .sider-brand .brand-actions .op-v22-sup-btn.op-v25-heart-exp:hover {
      background: rgba(244, 63, 94, 0.28) !important; border-color: rgba(251, 113, 133, 0.72) !important;
    }
    html body aside.ant-layout-sider .sider-brand .op-v22-collapsed-grid .op-v22-sup-btn.op-v25-heart-col {
      display: inline-flex !important; visibility: visible !important; opacity: 1 !important;
      order: 3 !important; width: 24px !important; height: 24px !important; min-width: 24px !important; min-height: 24px !important;
      align-items: center !important; justify-content: center !important; padding: 0 !important; margin: 0 !important;
      border-radius: 7px !important; background: rgba(244, 63, 94, 0.16) !important;
      border: 1px solid rgba(251, 113, 133, 0.48) !important; color: #fb7185 !important; cursor: pointer !important;
    }

    /* 2) ZERO-GAP BETWEEN LAST MENU ITEM (API DOCS) AND GITHUB / v1.3.0 */
    html body aside.ant-layout-sider .sider-nav,
    html body aside.ant-layout-sider .sider-utility,
    html body aside.ant-layout-sider .sider-footer,
    html body aside.ant-layout-sider .sidebar-pin,
    html body aside.ant-layout-sider .sidebar-pinned { flex: 0 0 auto !important; flex-grow: 0 !important; min-height: 0 !important; height: auto !important; margin-top: 0 !important; margin-bottom: 0 !important; }
    html body aside.ant-layout-sider .sider-scroll,
    html body aside.ant-layout-sider .sider-body,
    html body aside.ant-layout-sider .sider-nav,
    html body aside.ant-layout-sider .ant-menu {
      flex: 0 0 auto !important; flex-grow: 0 !important; height: auto !important; min-height: 0 !important;
      padding-bottom: 2px !important; margin-bottom: 0 !important;
    }
    html body aside.ant-layout-sider .sider-footer {
      margin-top: 4px !important; padding-top: 0 !important; flex: 0 0 auto !important;
    }

    /* 3) PRO 1-COLUMN LANGUAGE SWITCHER WITH CRISP FULL-COLOR SVG COUNTRY FLAGS */
    .op-v25-lang-wrap {
      position: relative !important;
      display: flex !important;
      flex-direction: column !important;
      width: 100% !important;
      box-sizing: border-box !important;
      margin: 0 !important;
      padding: 0 !important;
    }
    html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-v25-lang-wrap,
    html body aside.ant-layout-sider.op-is-collapsed .op-v25-lang-wrap {
      display: none !important;
    }
    .op-v25-flag {
      display: inline-flex !important;
      align-items: center !important;
      justify-content: center !important;
      width: 21px !important;
      height: 14px !important;
      border-radius: 3.5px !important;
      overflow: hidden !important;
      flex-shrink: 0 !important;
      border: 1px solid rgba(255, 255, 255, 0.22) !important;
      box-shadow: 0 1px 3px rgba(0, 0, 0, 0.35) !important;
    }
    .op-v25-flag svg {
      width: 100% !important;
      height: 100% !important;
      display: block !important;
    }
    .op-v25-cur-flag {
      display: inline-flex !important;
      align-items: center !important;
    }
    .op-v25-lang-wrap .op-v23-lang-drawer {
      display: none !important;
      flex-direction: column !important;
      margin: 0 9px 5px !important;
      padding: 6px !important;
      border-radius: 13px !important;
      background: linear-gradient(180deg, rgba(16, 22, 36, 0.99) 0%, rgba(10, 15, 26, 0.99) 100%) !important;
      border: 1px solid rgba(245, 196, 81, 0.42) !important;
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.08), 0 12px 26px rgba(0, 0, 0, 0.55) !important;
    }
    .op-v25-lang-wrap .op-v23-lang-drawer.is-open {
      display: flex !important;
    }
    .op-ld-col {
      display: flex !important;
      flex-direction: column !important;
      gap: 3px !important;
      max-height: 210px !important;
      overflow-y: auto !important;
      scrollbar-width: thin !important;
      scrollbar-color: rgba(245, 196, 81, 0.35) transparent !important;
    }
    .op-ld-row {
      display: flex !important;
      align-items: center !important;
      justify-content: space-between !important;
      gap: 8px !important;
      padding: 6px 9px !important;
      border-radius: 9px !important;
      background: rgba(255, 255, 255, 0.03) !important;
      border: 1px solid transparent !important;
      color: #e2e8f0 !important;
      cursor: pointer !important;
      user-select: none !important;
      transition: background .14s, border-color .14s, color .14s !important;
    }
    .op-ld-row:hover {
      background: rgba(245, 196, 81, 0.14) !important;
      border-color: rgba(245, 196, 81, 0.36) !important;
      color: #ffffff !important;
    }
    .op-ld-row.act {
      background: linear-gradient(135deg, rgba(16, 185, 129, 0.22), rgba(245, 196, 81, 0.12)) !important;
      border-color: rgba(52, 211, 153, 0.52) !important;
      color: #6ee7b7 !important;
    }
    .op-ld-row-l {
      display: inline-flex !important;
      align-items: center !important;
      gap: 9px !important;
      min-width: 0 !important;
    }
    .op-ld-row-name {
      font-size: 12px !important;
      font-weight: 600 !important;
      white-space: nowrap !important;
      overflow: hidden !important;
      text-overflow: ellipsis !important;
    }
    .op-ld-row-r {
      font-size: 12px !important;
      font-weight: 800 !important;
      color: #6ee7b7 !important;
      flex-shrink: 0 !important;
    }
  `;
  document.head.appendChild(s);
})();
/* === OP_V25_FINAL_CSS_END === */
/* === OP_V26_MENU_PRO_START === */
(function(){
  if(document.getElementById("ov-v26-menu-pro-style")) return;
  var s=document.createElement("style"); s.id="ov-v26-menu-pro-style";
  s.textContent = `
    /* ===== 1) FLOATING 2-COLUMN LANGUAGE OVERLAY WITH REAL SVG FLAGS (ZERO LAYOUT SHIFT) ===== */
    html body aside.ant-layout-sider .op-v25-lang-wrap {
      position: relative !important;
      overflow: visible !important;
      z-index: 40 !important;
    }
    html body aside.ant-layout-sider .op-sider-actions,
    html body aside.ant-layout-sider .ant-layout-sider-children {
      overflow-x: visible !important;
    }
    .op-v25-lang-wrap .op-v23-lang-drawer.op-v26-lang-overlay {
      position: absolute !important;
      bottom: calc(100% + 6px) !important;
      left: 9px !important;
      right: 9px !important;
      margin: 0 !important;
      padding: 8px !important;
      border-radius: 14px !important;
      background: linear-gradient(180deg, rgba(16, 23, 38, 0.99) 0%, rgba(10, 15, 27, 0.99) 100%) !important;
      backdrop-filter: blur(18px) !important;
      -webkit-backdrop-filter: blur(18px) !important;
      border: 1px solid rgba(245, 196, 81, 0.45) !important;
      box-shadow: 0 -10px 30px rgba(0, 0, 0, 0.68), 0 6px 20px rgba(0, 0, 0, 0.45), inset 0 1px 0 rgba(255, 255, 255, 0.10) !important;
      z-index: 120 !important;
    }
    .op-ld-grid26 {
      display: grid !important;
      grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
      gap: 5px !important;
      max-height: 205px !important;
      overflow-y: auto !important;
      scrollbar-width: none !important;
    }
    .op-ld-grid26::-webkit-scrollbar { display: none !important; }
    .op-ld-pill26 {
      display: flex !important;
      align-items: center !important;
      gap: 6px !important;
      padding: 6px 7px !important;
      border-radius: 9px !important;
      background: rgba(255, 255, 255, 0.045) !important;
      border: 1px solid rgba(255, 255, 255, 0.08) !important;
      color: #e2e8f0 !important;
      cursor: pointer !important;
      user-select: none !important;
      min-width: 0 !important;
      transition: background .14s ease, border-color .14s ease, transform .12s ease !important;
    }
    .op-ld-pill26:hover {
      background: rgba(245, 196, 81, 0.16) !important;
      border-color: rgba(245, 196, 81, 0.46) !important;
      color: #ffffff !important;
      transform: translateY(-1px) !important;
    }
    .op-ld-pill26.act {
      background: linear-gradient(135deg, rgba(16, 185, 129, 0.24), rgba(245, 196, 81, 0.14)) !important;
      border-color: rgba(52, 211, 153, 0.58) !important;
      color: #6ee7b7 !important;
    }
    .op-ld-pill26 .op-v25-flag {
      width: 18px !important;
      height: 12px !important;
      border-radius: 3px !important;
    }
    .op-ld-p26-name {
      font-size: 10.5px !important;
      font-weight: 600 !important;
      white-space: nowrap !important;
      overflow: hidden !important;
      text-overflow: ellipsis !important;
      flex: 1 1 auto !important;
      min-width: 0 !important;
    }
    .op-ld-p26-chk {
      font-size: 10.5px !important;
      font-weight: 800 !important;
      color: #6ee7b7 !important;
      flex-shrink: 0 !important;
    }

    /* ===== 2) PROFESSIONAL LUXURY SIDEBAR MENU (CLEAN TYPOGRAPHY, ICON BADGES & DIVIDERS) ===== */
    html body aside.ant-layout-sider .ant-menu {
      padding: 4px 8px 3px !important;
    }
    html body aside.ant-layout-sider .op-below-routing-wrap:empty {
      display: none !important;
      height: 0 !important;
      margin: 0 !important;
      padding: 0 !important;
    }
    /* Hairline Section Separators (Core / Infrastructure / System) */
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu > .op-v26-menu-sep {
      margin-top: 8px !important;
      position: relative !important;
      overflow: visible !important;
    }
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu > .op-v26-menu-sep::before {
      content: "" !important;
      position: absolute !important;
      top: -4.5px !important;
      left: 10px !important;
      right: 10px !important;
      height: 1px !important;
      background: linear-gradient(90deg, transparent, rgba(255, 255, 255, 0.11) 25%, rgba(255, 255, 255, 0.11) 75%, transparent) !important;
      pointer-events: none !important;
    }
    /* Keep selected gold bar on selected sep item */
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu > .op-v26-menu-sep.ant-menu-item-selected::before {
      top: 7px !important;
      bottom: 7px !important;
      height: auto !important;
      left: auto !important;
      right: auto !important;
      inset-inline-start: 2px !important;
      width: 3px !important;
      background: #f5c451 !important;
    }

    /* Expanded Menu Item: Refined Spacing, Crisp Font & Glass Icon Badges */
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-item,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-submenu-title,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-moved-top-nav {
      height: 33px !important;
      min-height: 33px !important;
      line-height: 33px !important;
      margin: 2px 0 !important;
      padding: 0 9px !important;
      gap: 9px !important;
      border-radius: 10px !important;
      color: rgba(226, 232, 240, 0.86) !important;
      font-size: 12.5px !important;
      font-weight: 500 !important;
      letter-spacing: 0.1px !important;
      border: 1px solid transparent !important;
      transition: background .16s ease, border-color .16s ease, color .16s ease, transform .14s ease !important;
    }
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-item:hover,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-submenu-title:hover,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav:hover {
      background: rgba(255, 255, 255, 0.06) !important;
      border-color: rgba(255, 255, 255, 0.08) !important;
      color: #ffffff !important;
    }
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-item-selected {
      background: linear-gradient(90deg, rgba(245, 196, 81, 0.20) 0%, rgba(245, 196, 81, 0.08) 65%, rgba(245, 196, 81, 0.02) 100%) !important;
      border: 1px solid rgba(245, 196, 81, 0.36) !important;
      box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.10), 0 4px 12px rgba(0, 0, 0, 0.22) !important;
      color: #fae08c !important;
      font-weight: 700 !important;
    }
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-item-selected::before {
      width: 3px !important;
      top: 7px !important;
      bottom: 7px !important;
      background: #f5c451 !important;
      box-shadow: 0 0 8px rgba(245, 196, 81, 0.78) !important;
    }

    /* Sleek 24x24 Glass Icon Container on Every Expanded Menu Item */
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-item > .anticon,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-item > .ant-menu-item-icon,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-submenu-title > .anticon,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-submenu-title > .ant-menu-item-icon,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav > svg {
      width: 24px !important;
      height: 24px !important;
      min-width: 24px !important;
      border-radius: 7px !important;
      display: inline-flex !important;
      align-items: center !important;
      justify-content: center !important;
      background: rgba(255, 255, 255, 0.045) !important;
      border: 1px solid rgba(255, 255, 255, 0.06) !important;
      color: rgba(203, 213, 225, 0.88) !important;
      margin: 0 !important;
      padding: 4px !important;
      box-sizing: border-box !important;
      flex-shrink: 0 !important;
      transition: background .16s ease, border-color .16s ease, color .16s ease, box-shadow .16s ease !important;
    }
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-item:hover > .anticon,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-item:hover > .ant-menu-item-icon,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-submenu-title:hover > .anticon,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-submenu-title:hover > .ant-menu-item-icon {
      background: rgba(245, 196, 81, 0.14) !important;
      border-color: rgba(245, 196, 81, 0.34) !important;
      color: #f7d273 !important;
    }
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-item-selected > .anticon,
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-item-selected > .ant-menu-item-icon {
      background: rgba(245, 196, 81, 0.22) !important;
      border-color: rgba(245, 196, 81, 0.52) !important;
      color: #fae08c !important;
      box-shadow: 0 0 10px rgba(245, 196, 81, 0.24) !important;
    }
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-title-content {
      margin-inline-start: 0 !important;
      font-weight: inherit !important;
      letter-spacing: inherit !important;
    }

    /* Clean Indented Submenus (Panel Settings / Xray Configs) */
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-sub.ant-menu-inline {
      background: rgba(9, 13, 22, 0.32) !important;
      border-radius: 10px !important;
      margin: 2px 4px 4px !important;
      padding: 3px 4px !important;
      border: 1px solid rgba(255, 255, 255, 0.05) !important;
    }
    html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-sub .ant-menu-item {
      height: 29px !important;
      min-height: 29px !important;
      line-height: 29px !important;
      font-size: 11.8px !important;
      padding-inline-start: 16px !important;
    }

    /* Collapsed Mode: Crisp Centered Pills & Zero Gap */
    html body aside.ant-layout-sider.ant-layout-sider-collapsed .ant-menu-item,
    html body aside.ant-layout-sider.op-is-collapsed .ant-menu-item,
    html body aside.ant-layout-sider.ant-layout-sider-collapsed .ant-menu-submenu-title,
    html body aside.ant-layout-sider.op-is-collapsed .ant-menu-submenu-title {
      width: 38px !important;
      height: 32px !important;
      min-height: 32px !important;
      margin: 2px auto !important;
      border-radius: 9px !important;
    }
    html body aside.ant-layout-sider.ant-layout-sider-collapsed .ant-menu-item-selected,
    html body aside.ant-layout-sider.op-is-collapsed .ant-menu-item-selected {
      background: rgba(245, 196, 81, 0.20) !important;
      border: 1px solid rgba(245, 196, 81, 0.48) !important;
      box-shadow: 0 0 12px rgba(245, 196, 81, 0.22) !important;
    }

    /* ===== 3) IRONCLAD ZERO-GAP FALLBACK RULES ===== */
    html body aside.ant-layout-sider .ant-layout-sider-children {
      display: flex !important;
      flex-direction: column !important;
      justify-content: flex-start !important;
    }
    html body aside.ant-layout-sider .ant-layout-sider-children > * {
      flex: 0 0 auto !important;
      margin-top: 0 !important;
      margin-bottom: 0 !important;
    }
    html body aside.ant-layout-sider .sider-footer {
      margin-top: 4px !important;
      margin-bottom: 0 !important;
    }
  `;
  document.head.appendChild(s);
})();
/* === OP_V26_MENU_PRO_END === */
/* === OP_V29_COMPLETE_START === */
(function () {
  if (window.__OP_V29_COMPLETE__) return;
  window.__OP_V29_COMPLETE__ = true;

  // ===== A) CLEAN CSS (NORMAL MENU + SEARCH SPACING + GITHUB SPACING + EXTERNAL PROXY POPOVER) =====
  if (!document.getElementById("ov-v29-complete-style")) {
    const s = document.createElement("style");
    s.id = "ov-v29-complete-style";
    s.textContent = `
      /* 1) Restore Natural Compact Sidebar Flow (Zero Stretched Gaps!) */
      html body aside.ant-layout-sider,
      html body aside.ant-layout-sider.ant-layout-sider-has-trigger {
        height: 100dvh !important;
        padding-bottom: 0 !important;
      }
      html body aside.ant-layout-sider .ant-layout-sider-trigger {
        display: none !important;
        height: 0 !important;
      }
      html body aside.ant-layout-sider .ant-layout-sider-children {
        display: flex !important;
        flex-direction: column !important;
        justify-content: flex-start !important;
        height: 100% !important;
        overflow-y: auto !important;
        overflow-x: hidden !important;
        scrollbar-width: none !important;
        padding-bottom: 10px !important;
        box-sizing: border-box !important;
      }
      html body aside.ant-layout-sider .ant-layout-sider-children::-webkit-scrollbar {
        display: none !important;
        width: 0 !important;
      }
      html body aside.ant-layout-sider .ant-menu.ant-menu-root {
        display: block !important;
        flex: 0 0 auto !important;
        height: auto !important;
        min-height: 0 !important;
        padding: 3px 8px 4px !important;
        margin: 0 !important;
      }
      html body aside.ant-layout-sider .ant-menu::before,
      html body aside.ant-layout-sider .ant-menu::after {
        display: none !important;
        content: none !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-root > .ant-menu-item,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .ant-menu-root > .ant-menu-submenu > .ant-menu-submenu-title,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav {
        height: 33px !important;
        min-height: 33px !important;
        line-height: 33px !important;
        margin: 2px 0 !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .ant-menu-root > .ant-menu-item,
      html body aside.ant-layout-sider.op-is-collapsed .ant-menu-root > .ant-menu-item,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .ant-menu-root > .ant-menu-submenu > .ant-menu-submenu-title,
      html body aside.ant-layout-sider.op-is-collapsed .ant-menu-root > .ant-menu-submenu > .ant-menu-submenu-title,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-below-routing-wrap .op-sider-resellers-nav,
      html body aside.ant-layout-sider.op-is-collapsed .op-below-routing-wrap .op-sider-resellers-nav {
        width: 38px !important;
        height: 32px !important;
        min-height: 32px !important;
        line-height: 32px !important;
        margin: 2px auto !important;
      }

      /* 2) Clean Spacing Between Top 4 Icons (or 2x2 Collapsed Grid) and Search Button */
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand {
        height: auto !important;
        min-height: 44px !important;
        padding: 7px 10px 9px !important;
        margin: 0 0 2px !important;
        display: flex !important;
        flex-direction: column !important;
        align-items: stretch !important;
        justify-content: center !important;
        gap: 10px !important;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08) !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .sider-brand,
      html body aside.ant-layout-sider.op-is-collapsed .sider-brand {
        padding: 5px 0 9px !important;
        margin: 0 0 4px !important;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08) !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-v29-search-wrap {
        margin: 10px 10px 6px !important;
        padding: 0 !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sidebar-command-trigger {
        position: relative !important;
        top: auto !important;
        transform: none !important;
        margin: 10px 10px 6px !important;
        width: calc(100% - 20px) !important;
        height: 33px !important;
        min-height: 33px !important;
        padding: 0 10px !important;
        border-radius: 10px !important;
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        background: rgba(255, 255, 255, 0.045) !important;
        border: 1px solid rgba(255, 255, 255, 0.11) !important;
        color: rgba(226, 232, 240, 0.84) !important;
        font-size: 12px !important;
        box-sizing: border-box !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .sider-brand .sidebar-command-trigger,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-v29-search-wrap .sidebar-command-trigger {
        margin: 0 !important;
        width: 100% !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-v29-search-wrap,
      html body aside.ant-layout-sider.op-is-collapsed .op-v29-search-wrap {
        margin: 9px auto 5px !important;
        display: flex !important;
        justify-content: center !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .sidebar-command-trigger,
      html body aside.ant-layout-sider.op-is-collapsed .sidebar-command-trigger {
        position: relative !important;
        top: auto !important;
        transform: none !important;
        margin: 9px auto 5px !important;
        width: 38px !important;
        height: 32px !important;
        min-width: 38px !important;
        min-height: 32px !important;
        padding: 0 !important;
        border-radius: 9px !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-v29-search-wrap .sidebar-command-trigger,
      html body aside.ant-layout-sider.op-is-collapsed .op-v29-search-wrap .sidebar-command-trigger {
        margin: 0 !important;
      }

      /* 3) Clean Separation Above & Below GitHub / v1.3.0 Row (Zero Collision with 6 Bottom Tiles!) */
      html body aside.ant-layout-sider .sider-footer {
        flex: 0 0 auto !important;
        margin: 6px 0 8px !important;
        padding: 0 8px !important;
      }
      html body aside.ant-layout-sider .op-version-bar-enhanced {
        margin: 0 2px 4px !important;
        padding: 7px 4px 5px !important;
        border-top: 1px solid rgba(255, 255, 255, 0.09) !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .sider-footer,
      html body aside.ant-layout-sider.op-is-collapsed .sider-footer {
        margin: 6px 0 7px !important;
        padding: 0 4px !important;
      }
      html body aside.ant-layout-sider .op-sider-actions {
        padding-top: 2px !important;
        margin-top: 0 !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid {
        gap: 7px !important;
        padding: 3px 9px 7px !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-overtun-btn,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-domains-btn,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-direct-btn,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-sider-theme-btn,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-tg-support-item,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-tile-grid .op-custom-logout-btn {
        height: 60px !important;
        min-height: 60px !important;
        max-height: 60px !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid {
        gap: 6px !important;
        padding: 3px 0 6px !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-slot,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-slot,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-overtun-btn,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-overtun-btn,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-domains-btn,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-domains-btn,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-direct-btn,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-direct-btn,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-sider-theme-btn,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-sider-theme-btn,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-tg-support-item,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-tg-support-item,
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-sider-tile-grid .op-custom-logout-btn,
      html body aside.ant-layout-sider.op-is-collapsed .op-sider-tile-grid .op-custom-logout-btn {
        width: 36px !important;
        height: 36px !important;
        min-width: 36px !important;
        min-height: 36px !important;
        border-radius: 9px !important;
      }

      /* 4) Keep VPN Sales Bot 1:1 Uniform with Telegram Bot */
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item,
      html body aside.ant-layout-sider .ant-menu .op-v27-salesbot-norm {
        height: 29px !important;
        min-height: 29px !important;
        max-height: 29px !important;
        line-height: 29px !important;
        margin: 2px 0 !important;
        padding: 0 9px !important;
        padding-inline-start: 16px !important;
        gap: 9px !important;
        border-radius: 10px !important;
        background: transparent !important;
        background-image: none !important;
        border: 1px solid transparent !important;
        box-shadow: none !important;
        color: rgba(226, 232, 240, 0.86) !important;
        font-size: 11.8px !important;
        font-weight: 500 !important;
        display: flex !important;
        align-items: center !important;
      }
      html body aside.ant-layout-sider .ant-menu .op-v27-salesbot-norm .op-v28-tg-ico-box {
        width: 24px !important;
        height: 24px !important;
        min-width: 24px !important;
        border-radius: 7px !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        background: rgba(255, 255, 255, 0.045) !important;
        border: 1px solid rgba(255, 255, 255, 0.06) !important;
        color: rgba(203, 213, 225, 0.88) !important;
        padding: 4px !important;
        flex-shrink: 0 !important;
      }
      html body aside.ant-layout-sider .ant-menu .op-v27-salesbot-norm:hover {
        background: rgba(255, 255, 255, 0.06) !important;
        color: #fff !important;
      }

      /* 5) External Proxy / Multi-IP Floating Popover on Inbound IP+N Badge */
      .op-v29-ep-pill {
        cursor: pointer !important;
        transition: filter .15s ease, transform .12s ease !important;
      }
      .op-v29-ep-pill:hover {
        filter: brightness(1.18) !important;
      }
      #op-v29-ep-pop {
        position: fixed !important;
        min-width: 255px !important;
        max-width: min(360px, calc(100vw - 24px)) !important;
        padding: 10px !important;
        border-radius: 14px !important;
        background: linear-gradient(165deg, rgba(18, 26, 42, 0.98) 0%, rgba(10, 15, 26, 0.99) 100%) !important;
        backdrop-filter: blur(16px) !important;
        -webkit-backdrop-filter: blur(16px) !important;
        border: 1px solid rgba(52, 211, 153, 0.45) !important;
        box-shadow: 0 18px 42px rgba(0, 0, 0, 0.68), inset 0 1px 0 rgba(255, 255, 255, 0.08) !important;
        color: #f1f5f9 !important;
        z-index: 99995 !important;
        display: none !important;
        flex-direction: column !important;
        gap: 7px !important;
        box-sizing: border-box !important;
      }
      #op-v29-ep-pop.is-open { display: flex !important; }
      .op-ep-hd {
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 8px !important;
        padding-bottom: 6px !important;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08) !important;
        font-size: 11.5px !important;
        font-weight: 800 !important;
        color: #6ee7b7 !important;
      }
      .op-ep-cnt {
        padding: 1px 7px !important;
        border-radius: 999px !important;
        background: rgba(52, 211, 153, 0.16) !important;
        border: 1px solid rgba(52, 211, 153, 0.38) !important;
        font-size: 10px !important;
        color: #6ee7b7 !important;
      }
      .op-ep-list {
        display: flex !important;
        flex-direction: column !important;
        gap: 5px !important;
        max-height: 240px !important;
        overflow-y: auto !important;
        scrollbar-width: thin !important;
      }
      .op-ep-row {
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 8px !important;
        padding: 6px 8px !important;
        border-radius: 9px !important;
        background: rgba(255, 255, 255, 0.04) !important;
        border: 1px solid rgba(255, 255, 255, 0.07) !important;
        cursor: pointer !important;
        direction: ltr !important;
        transition: background .14s, border-color .14s !important;
      }
      .op-ep-row:hover {
        background: rgba(52, 211, 153, 0.12) !important;
        border-color: rgba(52, 211, 153, 0.40) !important;
      }
      .op-ep-info {
        display: flex !important;
        flex-direction: column !important;
        gap: 2px !important;
        min-width: 0 !important;
        flex: 1 1 auto !important;
      }
      .op-ep-addr {
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important;
        font-size: 11.5px !important;
        font-weight: 700 !important;
        color: #f8fafc !important;
        white-space: nowrap !important;
        overflow: hidden !important;
        text-overflow: ellipsis !important;
      }
      .op-ep-meta {
        display: flex !important;
        align-items: center !important;
        gap: 5px !important;
        font-size: 10px !important;
        color: rgba(203, 213, 225, 0.72) !important;
      }
      .op-ep-tag {
        padding: 0 5px !important;
        border-radius: 4px !important;
        font-size: 9.5px !important;
        font-weight: 700 !important;
        background: rgba(245, 196, 81, 0.14) !important;
        border: 1px solid rgba(245, 196, 81, 0.34) !important;
        color: #f7d273 !important;
      }
      .op-ep-tag.pri {
        background: rgba(52, 211, 153, 0.16) !important;
        border-color: rgba(52, 211, 153, 0.42) !important;
        color: #6ee7b7 !important;
      }
      .op-ep-copy {
        flex-shrink: 0 !important;
        padding: 3px 7px !important;
        border-radius: 6px !important;
        background: rgba(255, 255, 255, 0.07) !important;
        border: 1px solid rgba(255, 255, 255, 0.12) !important;
        color: #e2e8f0 !important;
        font-size: 10px !important;
        font-weight: 700 !important;
      }
    `;
    document.head.appendChild(s);
  }

  // ===== B) EXTERNAL PROXY / MULTI-IP INSPECTOR (HOVER & CLICK ON IP +N PILL) =====
  const inbCache = { byPort: new Map(), byRemark: new Map(), list: [], lastFetch: 0 };

  function safeJsonParse(v) {
    if (!v) return null;
    if (typeof v === "object") return v;
    try { return JSON.parse(v); } catch (_) { return null; }
  }

  function ingestInboundsPayload(data) {
    if (!data) return;
    let arr = null;
    if (Array.isArray(data)) arr = data;
    else if (Array.isArray(data.obj)) arr = data.obj;
    else if (Array.isArray(data.data)) arr = data.data;
    else if (Array.isArray(data.inbounds)) arr = data.inbounds;
    else if (data.obj && Array.isArray(data.obj.inbounds)) arr = data.obj.inbounds;
    if (!arr || !arr.length) return;
    if (!arr.some((x) => x && typeof x === "object" && ("port" in x || "streamSettings" in x || "stream_settings" in x))) return;

    inbCache.list = arr;
    inbCache.byPort.clear();
    inbCache.byRemark.clear();
    arr.forEach((inb) => {
      const p = String(inb.port || "");
      const r = String(inb.remark || "").trim();
      if (p) {
        if (!inbCache.byPort.has(p)) inbCache.byPort.set(p, []);
        inbCache.byPort.get(p).push(inb);
      }
      if (r) inbCache.byRemark.set(r, inb);
    });
    inbCache.lastFetch = Date.now();
  }

  // Passive network tap (captures the exact inbound JSON the panel already fetches)
  if (!window.__opV29NetHook) {
    window.__opV29NetHook = true;
    const origFetch = window.fetch;
    if (typeof origFetch === "function") {
      window.fetch = function () {
        const url = typeof arguments[0] === "string" ? arguments[0] : (arguments[0] && arguments[0].url) || "";
        const pr = origFetch.apply(this, arguments);
        if (/inbound/i.test(url)) {
          pr.then((res) => {
            try { res.clone().json().then(ingestInboundsPayload).catch(() => {}); } catch (_) {}
          }).catch(() => {});
        }
        return pr;
      };
    }
    const origOpen = XMLHttpRequest.prototype.open;
    const origSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.open = function (m, url) {
      this.__opUrl = String(url || "");
      return origOpen.apply(this, arguments);
    };
    XMLHttpRequest.prototype.send = function () {
      if (this.__opUrl && /inbound/i.test(this.__opUrl)) {
        this.addEventListener("load", function () {
          try { ingestInboundsPayload(JSON.parse(this.responseText)); } catch (_) {}
        });
      }
      return origSend.apply(this, arguments);
    };
  }

  function getPanelBasePath() {
    const m = window.location.pathname.match(/^(.*?)\/(?:panel|inbounds|clients|nodes|hosts|groups|outbounds|routing|settings|xray|api)/i);
    return m ? m[1] : "";
  }

  async function ensureInboundsLoaded(force) {
    if (!force && inbCache.list.length && Date.now() - inbCache.lastFetch < 15000) return;
    const base = getPanelBasePath();
    const endpoints = [
      base + "/panel/api/inbounds/list",
      base + "/panel/inbound/list",
      base + "/api/inbounds/list",
      base + "/api/inbounds"
    ];
    for (const ep of endpoints) {
      try {
        const r = await fetch(ep, { credentials: "same-origin", cache: "no-store" });
        if (!r.ok) continue;
        const j = await r.json();
        ingestInboundsPayload(j);
        if (inbCache.list.length) return;
      } catch (_) {}
    }
  }

  function extractExternalEndpoints(inb, fallbackPrimary) {
    const items = [];
    const seen = new Set();
    const pushItem = (dest, port, remark, tag, isPrimary) => {
      const d = String(dest || "").trim();
      if (!d) return;
      const p = port ? String(port) : "";
      const key = d + ":" + p;
      if (seen.has(key)) return;
      seen.add(key);
      items.push({ dest: d, port: p, remark: String(remark || "").trim(), tag: String(tag || "").trim(), isPrimary: !!isPrimary });
    };

    if (inb) {
      const ss = safeJsonParse(inb.streamSettings || inb.stream_settings) || {};
      const epList = ss.externalProxy || ss.external_proxy || inb.externalProxy || inb.external_proxy || [];
      if (Array.isArray(epList) && epList.length) {
        epList.forEach((ep, idx) => {
          if (!ep || typeof ep !== "object") return;
          const tls = ep.forceTls && ep.forceTls !== "same" ? ep.forceTls.toUpperCase() : (ep.forceTls === "same" ? "TLS:Same" : "");
          pushItem(ep.dest || ep.address || ep.host, ep.port || inb.port, ep.remark || ("Proxy #" + (idx + 1)), tls || (idx === 0 ? "Proxy #1" : "External"), idx === 0);
        });
      }
      // Also include shareAddr if configured and not yet in list
      const share = (inb.shareAddr || inb.share_addr || "").trim();
      if (share && !items.some((x) => x.dest === share)) {
        pushItem(share, inb.port, "Share Address", "Main", items.length === 0);
      }
    }

    if (fallbackPrimary && !items.some((x) => x.dest === fallbackPrimary)) {
      items.unshift({ dest: fallbackPrimary, port: inb ? String(inb.port || "") : "", remark: "", tag: "Main", isPrimary: true });
    }
    return items;
  }

  function findIpPlusPill(target) {
    if (!target || target.nodeType !== 1) return null;
    if (window.__opV64ModalOpen && window.__opV64ModalOpen()) return null;
    if (target.closest("#op-v29-ep-pop, aside.ant-layout-sider, .ant-modal, .ant-drawer")) return null;
    const actBtn = target.closest("button, a, .ant-btn, .ant-switch, input, select");
    if (actBtn && !actBtn.classList.contains("op-v29-ep-pill")) {
      const bt = (actBtn.textContent || "").trim();
      if (!/^[a-zA-Z0-9.:_-]+\s*\+\s*\d+$/.test(bt)) return null;
    }
    let cur = target;
    for (let i = 0; i < 3 && cur && cur !== document.body; i++) {
      const txt = (cur.textContent || "").trim();
      if (txt.length > 0 && txt.length <= 42 && !cur.querySelector("button, .ant-btn, .ant-switch, input, table, .ant-table")) {
        const m = txt.match(/([a-zA-Z0-9.-]+)\s*\+\s*(\d+)/);
        if (m && cur.children.length <= 3) {
          cur.classList.add("op-v29-ep-pill");
          return { el: cur, primaryHost: m[1], extraCount: parseInt(m[2], 10) };
        }
      }
      cur = cur.parentElement;
    }
    return null;
  }

  function matchInboundFromPill(pillEl, primaryHost) {
    let card = pillEl.parentElement;
    for (let i = 0; i < 6 && card && card !== document.body; i++) {
      const ct = (card.textContent || "");
      if (/(?:Port|پورت)\s*[:：]?\s*\d+/i.test(ct)) break;
      card = card.parentElement;
    }
    const cardTxt = card ? (card.textContent || "") : "";
    const pm = cardTxt.match(/(?:Port|پورت)\s*[:：]?\s*(\d{2,5})/i);
    const portStr = pm ? pm[1] : "";

    if (portStr && inbCache.byPort.has(portStr)) {
      const cands = inbCache.byPort.get(portStr);
      if (cands.length === 1) return cands[0];
      const exact = cands.find((x) => (x.remark && cardTxt.includes(x.remark)) || JSON.stringify(x).includes(primaryHost));
      if (exact) return exact;
      return cands[0];
    }
    for (const [rem, inb] of inbCache.byRemark.entries()) {
      if (rem && cardTxt.includes(rem)) return inb;
    }
    return inbCache.list.find((x) => JSON.stringify(x).includes(primaryHost)) || null;
  }

  let popHideTimer = null;
  let pinnedPill = null;

  function getOrCreateEpPop() {
    let pop = document.getElementById("op-v29-ep-pop");
    if (pop) return pop;
    pop = document.createElement("div");
    pop.id = "op-v29-ep-pop";
    pop.addEventListener("mouseenter", () => { if (popHideTimer) { clearTimeout(popHideTimer); popHideTimer = null; } });
    pop.addEventListener("mouseleave", () => {
      if (!pinnedPill) {
        popHideTimer = setTimeout(() => pop.classList.remove("is-open"), 180);
      }
    });
    document.body.appendChild(pop);
    document.addEventListener("click", (e) => {
      if (!pop.classList.contains("is-open")) return;
      if (pop.contains(e.target) || (pinnedPill && pinnedPill.contains(e.target))) return;
      pinnedPill = null;
      pop.classList.remove("is-open");
    });
    return pop;
  }

  function positionEpPop(pop, anchorEl) {
    const r = anchorEl.getBoundingClientRect();
    const w = pop.offsetWidth || 275;
    const h = pop.offsetHeight || 120;
    let left = r.left + r.width / 2 - w / 2;
    left = Math.max(12, Math.min(left, window.innerWidth - w - 12));
    let top = r.top - h - 8;
    if (top < 12) top = r.bottom + 8;
    pop.style.left = Math.round(left) + "px";
    pop.style.top = Math.round(top) + "px";
  }

  function showEpPopover(hit, isClick) {
    if (window.__opV67ModalOpen && window.__opV67ModalOpen()) return;
    if (popHideTimer) { clearTimeout(popHideTimer); popHideTimer = null; }
    const pop = getOrCreateEpPop();
    const fa = /نمای کلی|ورودی‌ها|کلاینت‌ها/.test(document.body?.innerText?.slice(0, 320) || "");

    const renderNow = () => {
      const inb = matchInboundFromPill(hit.el, hit.primaryHost);
      const endpoints = extractExternalEndpoints(inb, hit.primaryHost);
      const title = inb && inb.remark ? inb.remark : (fa ? "آدرس‌های External Proxy" : "External Proxy Addresses");
      const rowsHtml = endpoints.map((ep) => {
        const fullAddr = ep.port ? (ep.dest + ":" + ep.port) : ep.dest;
        const metaParts = [];
        if (ep.tag) metaParts.push('<span class="op-ep-tag' + (ep.isPrimary ? " pri" : "") + '">' + ep.tag + '</span>');
        if (ep.remark) metaParts.push('<span>' + ep.remark + '</span>');
        return (
          '<div class="op-ep-row" data-copy="' + fullAddr + '" title="' + (fa ? "کلیک برای کپی" : "Click to copy") + '">' +
            '<div class="op-ep-info">' +
              '<span class="op-ep-addr">' + fullAddr + '</span>' +
              (metaParts.length ? '<div class="op-ep-meta">' + metaParts.join("") + '</div>' : "") +
            '</div>' +
            
          '</div>'
        );
      }).join("");

      pop.dir = fa ? "rtl" : "ltr";
      pop.innerHTML =
        '<div class="op-ep-hd">' +
          '<span>' + title + '</span>' +
          '<span class="op-ep-cnt">' + endpoints.length + (fa ? " آدرس" : " IPs") + '</span>' +
        '</div>' +
        '<div class="op-ep-list">' + rowsHtml + '</div>';

      pop.querySelectorAll(".op-ep-row").forEach((row) => {
        row.addEventListener("click", (ev) => {
          ev.stopPropagation();
          const val = row.getAttribute("data-copy") || "";
          const done = () => {
            const btn = row.querySelector(".op-ep-copy");
            if (btn) {
              const old = btn.textContent;
              btn.textContent = "✓";
              setTimeout(() => { btn.textContent = old; }, 1200);
            }
          };
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(val).then(done).catch(() => {
              const ta = document.createElement("textarea");
              ta.value = val; ta.style.cssText = "position:fixed;opacity:0";
              document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove(); done();
            });
          }
        });
      });

      pop.classList.add("is-open");
      positionEpPop(pop, hit.el);
    };

    if (isClick) {
      if (pinnedPill === hit.el && pop.classList.contains("is-open")) {
        pinnedPill = null;
        pop.classList.remove("is-open");
        return;
      }
      pinnedPill = hit.el;
    }

    renderNow();
    if (!inbCache.list.length) {
      ensureInboundsLoaded(true).then(renderNow);
    }
  }

  let activeHoverEl = null;
  document.addEventListener("mouseover", (e) => {
    const hit = findIpPlusPill(e.target);
    if (hit) {
      if (activeHoverEl !== hit.el) {
        activeHoverEl = hit.el;
        showEpPopover(hit, false);
      }
    } else if (activeHoverEl && !e.target.closest("#op-v29-ep-pop")) {
      activeHoverEl = null;
      if (!pinnedPill) {
        const pop = document.getElementById("op-v29-ep-pop");
        if (pop && pop.classList.contains("is-open")) {
          popHideTimer = setTimeout(() => pop.classList.remove("is-open"), 190);
        }
      }
    }
  });

  document.addEventListener("click", (e) => {
    const hit = findIpPlusPill(e.target);
    if (hit) {
      e.preventDefault();
      e.stopPropagation();
      showEpPopover(hit, true);
    }
  }, true);

  // Pre-warm inbound cache once when landing on /inbounds
  setTimeout(() => {
    if (/\/inbounds(\/|$)/i.test(window.location.pathname)) ensureInboundsLoaded(false);
  }, 900);
})();
/* === OP_V29_COMPLETE_END === */
/* === OP_V35_CLEAN_SB_START === */
(function () {
  if (window.__OP_V35_CLEAN_SB__) return;
  window.__OP_V35_CLEAN_SB__ = true;

  const STYLE_ID = "ov-v35-clean-sb-style";

  function injectV35Style() {
    if (document.getElementById(STYLE_ID)) return;
    const s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      /* 1) Clean Borderless Readable GitHub / v1.3.0 */
      html body aside.ant-layout-sider .sider-footer a,
      html body aside.ant-layout-sider .sider-version,
      html body aside.ant-layout-sider .sider-version *,
      html body .ant-drawer .drawer-footer .sider-version,
      html body .ant-drawer .drawer-footer .sider-version * {
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        color: #cbd5e1 !important;
        -webkit-text-fill-color: #cbd5e1 !important;
        opacity: 1 !important;
        visibility: visible !important;
        text-decoration: none !important;
      }
      html body aside.ant-layout-sider .sider-version,
      html body .ant-drawer .drawer-footer .sider-version {
        display: inline-flex !important;
        align-items: center !important;
        gap: 6px !important;
        padding: 2px 3px !important;
        font-size: 11.5px !important;
        font-weight: 600 !important;
        line-height: 1.2 !important;
      }
      html body aside.ant-layout-sider .sider-version svg,
      html body .ant-drawer .drawer-footer .sider-version svg {
        color: #cbd5e1 !important;
        fill: currentColor !important;
        width: 14px !important;
        height: 14px !important;
      }
      html body aside.ant-layout-sider .sider-version:hover,
      html body aside.ant-layout-sider .sider-version:hover *,
      html body aside.ant-layout-sider .sider-version:hover svg {
        color: #f7d273 !important;
        fill: #f7d273 !important;
        -webkit-text-fill-color: #f7d273 !important;
      }

      /* 2) Pure-CSS Native "ربات فروش" Styling (1:1 Match with Telegram Bot, Zero DOM Touch, Native Click Intact!) */
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item,
      html body .ant-drawer .ant-menu .op-sider-salesbot-item {
        height: 29px !important;
        min-height: 29px !important;
        max-height: 29px !important;
        line-height: 29px !important;
        margin: 2px 0 !important;
        padding: 0 9px !important;
        padding-inline-start: 16px !important;
        gap: 9px !important;
        border-radius: 10px !important;
        background: transparent !important;
        background-image: none !important;
        border: 1px solid transparent !important;
        box-shadow: none !important;
        color: rgba(226, 232, 240, 0.86) !important;
        font-size: 11.8px !important;
        font-weight: 500 !important;
        letter-spacing: 0.1px !important;
        display: flex !important;
        flex-direction: row !important;
        flex-wrap: nowrap !important;
        align-items: center !important;
        justify-content: flex-start !important;
        white-space: nowrap !important;
        overflow: hidden !important;
        cursor: pointer !important;
        -webkit-text-fill-color: currentColor !important;
      }
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item *,
      html body .ant-drawer .ant-menu .op-sider-salesbot-item * {
        color: inherit !important;
        -webkit-text-fill-color: currentColor !important;
        font-size: 11.8px !important;
        font-weight: inherit !important;
        white-space: nowrap !important;
      }
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item > svg,
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item > .anticon,
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item > span:first-child:has(svg),
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item > a > svg,
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item > a > .anticon {
        width: 24px !important;
        height: 24px !important;
        min-width: 24px !important;
        border-radius: 7px !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        background: rgba(255, 255, 255, 0.045) !important;
        border: 1px solid rgba(255, 255, 255, 0.06) !important;
        color: rgba(203, 213, 225, 0.88) !important;
        padding: 4px !important;
        margin: 0 !important;
        box-sizing: border-box !important;
        flex-shrink: 0 !important;
        box-shadow: none !important;
      }
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item:hover {
        background: rgba(255, 255, 255, 0.06) !important;
        border-color: rgba(255, 255, 255, 0.08) !important;
        color: #ffffff !important;
      }
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item:hover > svg,
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item:hover > .anticon,
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item:hover > span:first-child:has(svg) {
        background: rgba(245, 196, 81, 0.14) !important;
        border-color: rgba(245, 196, 81, 0.34) !important;
        color: #f7d273 !important;
      }
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item.ant-menu-item-selected,
      html body aside.ant-layout-sider .ant-menu .op-sider-salesbot-item.active {
        background: linear-gradient(90deg, rgba(245, 196, 81, 0.20) 0%, rgba(245, 196, 81, 0.08) 65%, rgba(245, 196, 81, 0.02) 100%) !important;
        border: 1px solid rgba(245, 196, 81, 0.36) !important;
        color: #fae08c !important;
        font-weight: 700 !important;
      }

      /* 3) Keep Modern VIP Glass Styling on /settings/sales-bot Page */
      body.op-v35-sb-route .op-v35-sb-root { max-width: 1200px !important; margin: 6px auto 38px !important; display: flex !important; flex-direction: column !important; gap: 16px !important; color: #f1f5f9 !important; }
      body.op-v35-sb-route .op-v35-sb-hero { position: relative !important; overflow: hidden !important; padding: 20px 24px !important; border-radius: 20px !important; background: radial-gradient(circle at 92% 0%, rgba(245, 196, 81, 0.16), transparent 42%), radial-gradient(circle at 8% 100%, rgba(56, 189, 248, 0.14), transparent 46%), linear-gradient(155deg, rgba(22, 31, 49, 0.96) 0%, rgba(12, 18, 30, 0.98) 100%) !important; border: 1px solid rgba(255, 255, 255, 0.10) !important; box-shadow: 0 18px 42px rgba(0, 0, 0, 0.36) !important; }
      body.op-v35-sb-route .op-v35-sb-surface { border-radius: 20px !important; background: linear-gradient(165deg, rgba(20, 29, 46, 0.90) 0%, rgba(11, 17, 29, 0.96) 100%) !important; border: 1px solid rgba(255, 255, 255, 0.09) !important; padding: 22px 24px !important; box-shadow: 0 16px 38px rgba(0, 0, 0, 0.34) !important; }
      body.op-v35-sb-route .op-v35-sb-root input:not([type="checkbox"]):not([type="radio"]),
      body.op-v35-sb-route .op-v35-sb-root textarea,
      body.op-v35-sb-route .op-v35-sb-root select { height: 40px !important; background: rgba(7, 11, 20, 0.88) !important; border: 1px solid rgba(255, 255, 255, 0.12) !important; border-radius: 11px !important; color: #f8fafc !important; padding: 0 13px !important; font-size: 12.5px !important; }
      body.op-v35-sb-route .op-v35-sb-root textarea { height: auto !important; padding: 10px 13px !important; }
      body.op-v35-sb-route .op-v35-sb-root pre { border-radius: 12px !important; background: #060a13 !important; border: 1px solid rgba(56, 189, 248, 0.24) !important; padding: 13px 15px !important; color: #a7f3d0 !important; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important; font-size: 11.5px !important; direction: ltr !important; text-align: left !important; max-height: 240px !important; overflow: auto !important; }
    `;
    document.head.appendChild(s);
  }

  function enhanceSalesBotPageOnly() {
    const onSb = /sales[-_]?bot/i.test(window.location.pathname);
    document.body.classList.toggle("op-v35-sb-route", onSb);
    if (!onSb) return;
    const main = document.querySelector("main, .ant-layout-content");
    if (!main) return;
    const root = main.querySelector("[id*='salesbot'], [class*='salesbot'], .op-sb-page, .op-sb-root") || Array.from(main.children).find((ch) => ch.offsetHeight > 60) || main;
    root.classList.add("op-v35-sb-root");
    Array.from(root.children).forEach((ch, idx) => {
      if (ch.tagName !== "DIV" && ch.tagName !== "SECTION") return;
      if (idx === 0 && !ch.querySelector("input, pre, table")) ch.classList.add("op-v35-sb-hero");
      else ch.classList.add("op-v35-sb-surface");
    });
  }

  function tickV35() {
    injectV35Style();
    // Safety net ONLY: if duplicates ever exist, remove extras without touching the real first item
    document.querySelectorAll(".ant-menu-sub").forEach((ul) => {
      const items = Array.from(ul.querySelectorAll(":scope > .op-sider-salesbot-item"));
      for (let i = 1; i < items.length; i++) items[i].remove();
    });
    enhanceSalesBotPageOnly();
  }

  const pPush = history.pushState;
  history.pushState = function () { const r = pPush.apply(this, arguments); setTimeout(tickV35, 60); return r; };
  window.addEventListener("popstate", () => setTimeout(tickV35, 60));
  window.addEventListener("load", tickV35);
  setTimeout(tickV35, 120);
  setTimeout(tickV35, 800);
})();
/* === OP_V35_CLEAN_SB_END === */
/* === OP_V38_MAIN_START === */
(function () {
  if (window.__OP_V38_MAIN__) return;
  window.__OP_V38_MAIN__ = true;

  const STYLE_ID = "ov-v38-main-style";

  function injectV38MainCss() {
    if (document.getElementById(STYLE_ID)) return;
    const s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      /* 1) IDENTICAL 24x24 ROUNDED-SQUARE ICON BOX FOR RESELLERS (نمایندگان) & CUSTOM NAV ITEMS */
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-moved-top-nav {
        position: relative !important;
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        justify-content: flex-start !important;
        gap: 9px !important;
        height: 33px !important;
        min-height: 33px !important;
        line-height: 33px !important;
        margin: 2px 0 !important;
        padding: 0 9px !important;
        border-radius: 10px !important;
        color: rgba(226, 232, 240, 0.86) !important;
        border: 1px solid transparent !important;
        background: transparent !important;
        box-sizing: border-box !important;
        transition: background .16s ease, border-color .16s ease, color .16s ease !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav:hover,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-moved-top-nav:hover {
        background: rgba(255, 255, 255, 0.06) !important;
        border-color: rgba(255, 255, 255, 0.08) !important;
        color: #ffffff !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav.op-v38-nav-active,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav.active,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav.ant-menu-item-selected {
        background: linear-gradient(90deg, rgba(245, 196, 81, 0.20) 0%, rgba(245, 196, 81, 0.08) 65%, rgba(245, 196, 81, 0.02) 100%) !important;
        border: 1px solid rgba(245, 196, 81, 0.36) !important;
        box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.10), 0 4px 12px rgba(0, 0, 0, 0.22) !important;
        color: #fae08c !important;
        font-weight: 700 !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav.op-v38-nav-active::before {
        content: "" !important;
        display: block !important;
        position: absolute !important;
        inset-inline-start: 2px !important;
        top: 7px !important;
        bottom: 7px !important;
        width: 3px !important;
        border-radius: 99px !important;
        background: #f5c451 !important;
        box-shadow: 0 0 8px rgba(245, 196, 81, 0.78) !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-v38-ico-box {
        width: 24px !important;
        height: 24px !important;
        min-width: 24px !important;
        min-height: 24px !important;
        border-radius: 7px !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        background: rgba(255, 255, 255, 0.045) !important;
        border: 1px solid rgba(255, 255, 255, 0.06) !important;
        color: rgba(203, 213, 225, 0.88) !important;
        margin: 0 !important;
        padding: 4px !important;
        box-sizing: border-box !important;
        flex-shrink: 0 !important;
        transition: background .16s ease, border-color .16s ease, color .16s ease, box-shadow .16s ease !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-v38-ico-box svg {
        width: 14px !important;
        height: 14px !important;
        display: block !important;
        color: currentColor !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-resellers-nav:hover .op-v38-ico-box,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-moved-top-nav:hover .op-v38-ico-box {
        background: rgba(245, 196, 81, 0.14) !important;
        border-color: rgba(245, 196, 81, 0.34) !important;
        color: #f7d273 !important;
      }
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-resellers-nav.op-v38-nav-active .op-v38-ico-box,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-sider-resellers-nav.active .op-v38-ico-box {
        background: rgba(245, 196, 81, 0.22) !important;
        border-color: rgba(245, 196, 81, 0.52) !important;
        color: #fae08c !important;
        box-shadow: 0 0 10px rgba(245, 196, 81, 0.24) !important;
      }
      html body aside.ant-layout-sider.ant-layout-sider-collapsed .op-v38-ico-box,
      html body aside.ant-layout-sider.op-is-collapsed .op-v38-ico-box {
        background: transparent !important;
        border: none !important;
        box-shadow: none !important;
        width: auto !important;
        height: auto !important;
        padding: 0 !important;
      }

      /* 2) CRISP, UNCLIPPED "فارسی" & LANGUAGE POPUP IN OVER-PANEL */
      .op-v25-lang-wrap .op-v23-lang-drawer.op-v26-lang-overlay {
        left: 5px !important;
        right: 5px !important;
        padding: 7px 6px !important;
      }
      .op-ld-grid26 {
        display: grid !important;
        grid-template-columns: repeat(2, minmax(0, 1fr)) !important;
        gap: 5px !important;
        direction: ltr !important;
      }
      .op-ld-pill26 {
        position: relative !important;
        display: flex !important;
        flex-direction: row !important;
        align-items: center !important;
        justify-content: flex-start !important;
        gap: 6px !important;
        padding: 6px 7px !important;
        min-height: 30px !important;
        direction: ltr !important;
        box-sizing: border-box !important;
      }
      .op-ld-pill26 .op-v25-flag {
        width: 18px !important;
        height: 12px !important;
        flex-shrink: 0 !important;
      }
      .op-ld-p26-name {
        font-family: Vazirmatn, "Vazir", "IRANSans", "Segoe UI", Tahoma, sans-serif !important;
        font-size: 11px !important;
        font-weight: 600 !important;
        letter-spacing: 0 !important;
        line-height: 1.35 !important;
        white-space: nowrap !important;
        overflow: hidden !important;
        text-overflow: ellipsis !important;
        flex: 1 1 auto !important;
        min-width: 0 !important;
        text-align: start !important;
        unicode-bidi: plaintext !important;
      }
      /* Replace wide ✓ text with a sleek 6px glowing emerald indicator dot so "فارسی" NEVER gets clipped! */
      .op-ld-p26-chk {
        font-size: 0 !important;
        width: 6px !important;
        height: 6px !important;
        min-width: 6px !important;
        border-radius: 50% !important;
        background: #34d399 !important;
        box-shadow: 0 0 7px rgba(52, 211, 153, 0.9) !important;
        display: inline-block !important;
        flex-shrink: 0 !important;
      }
      html body aside.ant-layout-sider .op-v22-lang-bar {
        font-family: Vazirmatn, "Vazir", "IRANSans", "Segoe UI", Tahoma, sans-serif !important;
        letter-spacing: 0 !important;
      }
      html body aside.ant-layout-sider .op-v22-lang-bar-right {
        gap: 6px !important;
        letter-spacing: 0 !important;
      }
      html body aside.ant-layout-sider .op-v22-lang-code {
        font-family: Vazirmatn, "Vazir", "IRANSans", "Segoe UI", Tahoma, sans-serif !important;
        font-size: 11.5px !important;
        font-weight: 700 !important;
        letter-spacing: 0 !important;
      }
    `;
    document.head.appendChild(s);
  }

  function fixResellersIconAndLangText() {
    injectV38MainCss();
    const sider = document.querySelector("aside.ant-layout-sider");
    if (!sider) return;

    // 1) Wrap Resellers (نمایندگان) icon in .op-v38-ico-box so it matches Overview/Inbounds/Clients 1:1
    const onResellers = /reseller/i.test(window.location.pathname) || !!document.querySelector("[id*='reseller'], [class*='reseller-page']");
    sider.querySelectorAll(".op-below-routing-wrap .op-sider-resellers-nav, .op-below-routing-wrap .op-moved-top-nav").forEach((el) => {
      el.classList.toggle("op-v38-nav-active", onResellers && el.classList.contains("op-sider-resellers-nav"));
      if (el.querySelector(".op-v38-ico-box")) return;
      const ico = el.querySelector(".op-sider-resellers-ico, .anticon, .ant-menu-item-icon");
      if (ico) {
        ico.classList.add("op-v38-ico-box");
      } else {
        const svg = el.querySelector("svg");
        if (svg && svg.parentNode) {
          const box = document.createElement("span");
          box.className = "op-v38-ico-box";
          svg.parentNode.insertBefore(box, svg);
          box.appendChild(svg);
        }
      }
    });

    // 2) Ensure the Persian pill label is always exact crisp "فارسی" (never garbled/truncated)
    document.querySelectorAll(".op-ld-pill26").forEach((pill) => {
      const nm = pill.querySelector(".op-ld-p26-name");
      if (!nm) return;
      const t = (nm.textContent || "").trim();
      if (/فارسی|persian|^fa$/i.test(t) || (pill.innerHTML.includes("#239f40") && pill.innerHTML.includes("#da0000"))) {
        if (t !== "فارسی") nm.textContent = "فارسی";
        nm.setAttribute("dir", "rtl");
      }
    });
    const curCode = document.querySelector("aside.ant-layout-sider .op-v22-lang-code");
    if (curCode && /فارسی|persian/i.test(curCode.textContent || "")) {
      if (curCode.textContent.trim() !== "فارسی") curCode.textContent = "فارسی";
    }
  }

  let tm = null;
  function kick() {
    if (tm) clearTimeout(tm);
    tm = setTimeout(fixResellersIconAndLangText, 40);
  }
  window.addEventListener("load", kick);
  window.addEventListener("popstate", kick);
  document.addEventListener("click", (e) => {
    if (e.target && e.target.closest(".op-v22-lang-bar, .op-sider-resellers-nav, aside.ant-layout-sider")) {
      setTimeout(fixResellersIconAndLangText, 30);
    }
  });
  setTimeout(fixResellersIconAndLangText, 120);
  setTimeout(fixResellersIconAndLangText, 850);
  // v87 opt: removed redundant v38 full-body subtree observer
})();
/* === OP_V38_MAIN_END === */
/* === OP_V40_VIDEO_FIXES_START === */
(function () {
  if (window.__OP_V40_VIDEO_FIXES__) return;
  window.__OP_V40_VIDEO_FIXES__ = true;

  const STYLE_ID = "ov-v40-video-fixes-style";

  function injectV40Style() {
    if (document.getElementById(STYLE_ID)) return;
    const s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      /* ===== 1) EXTERNAL PROXY POPUP: CLEAN DISPLAY-ONLY (NO COPY BUTTON) ===== */
      #op-v29-ep-pop .op-ep-copy {
        display: none !important;
      }
      #op-v29-ep-pop .op-ep-row {
        cursor: default !important;
        padding: 7px 10px !important;
      }
      #op-v29-ep-pop .op-ep-row:hover {
        background: rgba(52, 211, 153, 0.08) !important;
      }

      /* ===== 2) ZERO-LAG SUBMENU OPEN & CLOSE (NO LINGERING BOX ON "تنظیمات پنل") ===== */
      html body aside.ant-layout-sider .ant-menu-sub,
      html body aside.ant-layout-sider .ant-menu-sub.ant-menu-inline,
      html body aside.ant-layout-sider .ant-menu-sub.ant-motion-collapse,
      html body aside.ant-layout-sider .ant-menu-submenu-title {
        transition: background 0.10s ease, color 0.10s ease, border-color 0.10s ease !important;
        animation: none !important;
      }
      html body aside.ant-layout-sider .ant-menu-submenu:not(.ant-menu-submenu-open) > .ant-menu-sub,
      html body aside.ant-layout-sider .ant-menu-sub.ant-motion-collapse-leave,
      html body aside.ant-layout-sider .ant-menu-sub.ant-motion-collapse-leave-active {
        display: none !important;
        height: 0 !important;
        padding: 0 !important;
        margin: 0 !important;
        border: 0 !important;
        background: transparent !important;
        box-shadow: none !important;
        opacity: 0 !important;
      }

      /* ===== 3) HD SHARP SVG FLAGS & CRISP TYPOGRAPHY IN LANGUAGE PICKER ===== */
      .op-v25-flag {
        position: relative !important;
        width: 22px !important;
        height: 15px !important;
        border-radius: 3.5px !important;
        overflow: hidden !important;
        border: 1px solid rgba(255, 255, 255, 0.26) !important;
        box-shadow: 0 1px 4px rgba(0, 0, 0, 0.42), inset 0 1px 0 rgba(255, 255, 255, 0.22) !important;
        flex-shrink: 0 !important;
      }
      .op-v25-flag::after {
        content: "" !important;
        position: absolute !important;
        inset: 0 !important;
        background: linear-gradient(180deg, rgba(255, 255, 255, 0.16) 0%, rgba(255, 255, 255, 0) 52%, rgba(0, 0, 0, 0.12) 100%) !important;
        pointer-events: none !important;
      }
      .op-ld-pill26 .op-v25-flag {
        width: 21px !important;
        height: 14px !important;
      }
      .op-ld-pill26 {
        padding: 6.5px 8px !important;
        gap: 7px !important;
        border-radius: 10px !important;
        -webkit-font-smoothing: antialiased !important;
      }
      .op-ld-p26-name {
        font-size: 11.4px !important;
        font-weight: 600 !important;
        color: #f1f5f9 !important;
        -webkit-font-smoothing: antialiased !important;
      }
      .op-ld-pill26.act .op-ld-p26-name {
        color: #6ee7b7 !important;
        font-weight: 700 !important;
      }

      /* ===== 4) VIP PRO GLASS REDESIGN FOR RESELLERS PAGE (/resellers - نمایندگان) ===== */
      @keyframes opV40ResFade {
        from { opacity: 0; transform: translateY(7px); }
        to { opacity: 1; transform: translateY(0); }
      }
      body.op-v40-res-route .op-v40-res-root {
        max-width: 1220px !important;
        margin: 6px auto 40px !important;
        padding: 2px 4px !important;
        display: flex !important;
        flex-direction: column !important;
        gap: 15px !important;
        color: #f1f5f9 !important;
        animation: opV40ResFade 0.26s ease both !important;
        box-sizing: border-box !important;
      }

      /* VIP Hero Header Card */
      body.op-v40-res-route .op-v40-res-hero {
        position: relative !important;
        overflow: hidden !important;
        padding: 20px 24px !important;
        border-radius: 20px !important;
        background:
          radial-gradient(circle at 92% 0%, rgba(245, 196, 81, 0.20), transparent 45%),
          radial-gradient(circle at 8% 100%, rgba(56, 189, 248, 0.16), transparent 48%),
          linear-gradient(155deg, rgba(24, 34, 54, 0.96) 0%, rgba(12, 18, 31, 0.98) 100%) !important;
        border: 1px solid rgba(245, 196, 81, 0.30) !important;
        box-shadow: 0 18px 44px rgba(0, 0, 0, 0.40), inset 0 1px 0 rgba(255, 255, 255, 0.10) !important;
      }
      body.op-v40-res-route .op-v40-res-hero::before {
        content: "" !important;
        position: absolute !important;
        top: 0 !important;
        left: 10% !important;
        right: 10% !important;
        height: 2.5px !important;
        background: linear-gradient(90deg, transparent, #f5c451 35%, #38bdf8 70%, transparent) !important;
        box-shadow: 0 0 14px rgba(245, 196, 81, 0.55) !important;
        pointer-events: none !important;
      }

      /* Portal URL Banner Card */
      body.op-v40-res-route .op-v40-res-portal {
        position: relative !important;
        overflow: hidden !important;
        padding: 15px 20px !important;
        border-radius: 17px !important;
        background:
          radial-gradient(circle at 12% 50%, rgba(56, 189, 248, 0.14), transparent 48%),
          linear-gradient(150deg, rgba(20, 30, 48, 0.94) 0%, rgba(11, 17, 29, 0.98) 100%) !important;
        border: 1px solid rgba(56, 189, 248, 0.28) !important;
        box-shadow: 0 12px 30px rgba(0, 0, 0, 0.30), inset 0 1px 0 rgba(255, 255, 255, 0.07) !important;
      }
      body.op-v40-res-route .op-v40-res-portal::before {
        content: "" !important;
        position: absolute !important;
        inset-inline-start: 0 !important;
        top: 16% !important;
        bottom: 16% !important;
        width: 3px !important;
        border-radius: 99px !important;
        background: linear-gradient(180deg, #38bdf8, #f5c451) !important;
        box-shadow: 0 0 10px rgba(56, 189, 248, 0.65) !important;
      }
      body.op-v40-res-route .op-v40-res-portal code,
      body.op-v40-res-route .op-v40-res-portal a[href*="reseller"] {
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
        direction: ltr !important;
        background: rgba(7, 11, 20, 0.80) !important;
        border: 1px solid rgba(56, 189, 248, 0.28) !important;
        border-radius: 9px !important;
        padding: 4px 10px !important;
        color: #7dd3fc !important;
      }

      /* 4 Elevated Glass KPI Cards */
      body.op-v40-res-route .op-v40-res-kpi-grid {
        display: grid !important;
        grid-template-columns: repeat(4, minmax(0, 1fr)) !important;
        gap: 14px !important;
      }
      @media (max-width: 960px) {
        body.op-v40-res-route .op-v40-res-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)) !important; }
      }
      body.op-v40-res-route .op-v40-res-kpi {
        position: relative !important;
        overflow: hidden !important;
        padding: 16px 19px !important;
        border-radius: 17px !important;
        background: linear-gradient(160deg, rgba(26, 37, 58, 0.88) 0%, rgba(13, 19, 32, 0.96) 100%) !important;
        border: 1px solid rgba(255, 255, 255, 0.10) !important;
        box-shadow: 0 12px 28px rgba(0, 0, 0, 0.28), inset 0 1px 0 rgba(255, 255, 255, 0.08) !important;
        transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease !important;
      }
      body.op-v40-res-route .op-v40-res-kpi::before {
        content: "" !important;
        position: absolute !important;
        top: 0 !important;
        left: 14% !important;
        right: 14% !important;
        height: 2.5px !important;
      }
      body.op-v40-res-route .op-v40-res-kpi:nth-child(1)::before { background: linear-gradient(90deg, transparent, #38bdf8, transparent) !important; }
      body.op-v40-res-route .op-v40-res-kpi:nth-child(2)::before { background: linear-gradient(90deg, transparent, #34d399, transparent) !important; }
      body.op-v40-res-route .op-v40-res-kpi:nth-child(3)::before { background: linear-gradient(90deg, transparent, #f5c451, transparent) !important; }
      body.op-v40-res-route .op-v40-res-kpi:nth-child(4)::before { background: linear-gradient(90deg, transparent, #a78bfa, transparent) !important; }
      body.op-v40-res-route .op-v40-res-kpi:hover {
        transform: translateY(-2.5px) !important;
        border-color: rgba(245, 196, 81, 0.36) !important;
        box-shadow: 0 16px 34px rgba(0, 0, 0, 0.40) !important;
      }

      /* Filter & Search Dock */
      body.op-v40-res-route .op-v40-res-toolbar {
        padding: 12px 15px !important;
        border-radius: 16px !important;
        background: rgba(12, 18, 31, 0.86) !important;
        border: 1px solid rgba(255, 255, 255, 0.09) !important;
        box-shadow: 0 10px 24px rgba(0, 0, 0, 0.24) !important;
      }
      body.op-v40-res-route .op-v40-res-root input:not([type="checkbox"]):not([type="radio"]),
      body.op-v40-res-route .op-v40-res-root select {
        height: 40px !important;
        background: rgba(7, 11, 20, 0.90) !important;
        border: 1px solid rgba(255, 255, 255, 0.13) !important;
        border-radius: 11px !important;
        color: #f8fafc !important;
        padding: 0 13px !important;
        font-size: 12.8px !important;
        outline: none !important;
        transition: border-color 0.16s ease, box-shadow 0.16s ease !important;
      }
      body.op-v40-res-route .op-v40-res-root input:focus,
      body.op-v40-res-route .op-v40-res-root select:focus {
        border-color: rgba(245, 196, 81, 0.68) !important;
        box-shadow: 0 0 0 3px rgba(245, 196, 81, 0.16) !important;
      }

      /* Buttons inside Resellers Page */
      body.op-v40-res-route .op-v40-res-root button {
        border-radius: 10px !important;
        font-weight: 700 !important;
        transition: transform 0.14s ease, filter 0.14s ease, box-shadow 0.14s ease, border-color 0.14s ease !important;
      }
      body.op-v40-res-route .op-v40-res-root button:hover {
        transform: translateY(-1px) !important;
        filter: brightness(1.09) !important;
      }
      body.op-v40-res-route .op-v40-res-btn-gold {
        background: linear-gradient(135deg, #f7d273 0%, #eab308 55%, #d97706 100%) !important;
        border: 1px solid rgba(254, 240, 138, 0.50) !important;
        color: #0b1120 !important;
        -webkit-text-fill-color: #0b1120 !important;
        box-shadow: 0 8px 22px rgba(245, 196, 81, 0.30), inset 0 1px 0 rgba(255, 255, 255, 0.42) !important;
      }
      body.op-v40-res-route .op-v40-res-btn-gold * {
        color: #0b1120 !important;
        -webkit-text-fill-color: #0b1120 !important;
      }

      /* Main Resellers List / Empty State / Table Container */
      body.op-v40-res-route .op-v40-res-surface {
        border-radius: 19px !important;
        background: linear-gradient(165deg, rgba(20, 29, 46, 0.90) 0%, rgba(11, 16, 28, 0.97) 100%) !important;
        border: 1px solid rgba(255, 255, 255, 0.09) !important;
        box-shadow: 0 16px 38px rgba(0, 0, 0, 0.34), inset 0 1px 0 rgba(255, 255, 255, 0.06) !important;
        padding: 18px 20px !important;
      }
      body.op-v40-res-route .op-v40-res-root table {
        width: 100% !important;
        border-collapse: separate !important;
        border-spacing: 0 !important;
        border-radius: 14px !important;
        overflow: hidden !important;
        background: rgba(8, 12, 22, 0.72) !important;
        border: 1px solid rgba(255, 255, 255, 0.08) !important;
      }
      body.op-v40-res-route .op-v40-res-root table th {
        background: rgba(255, 255, 255, 0.045) !important;
        color: #f7d273 !important;
        font-size: 11.8px !important;
        font-weight: 700 !important;
        padding: 12px 14px !important;
        border-bottom: 1px solid rgba(255, 255, 255, 0.08) !important;
      }
      body.op-v40-res-route .op-v40-res-root table td {
        padding: 12px 14px !important;
        font-size: 12.4px !important;
        color: #e2e8f0 !important;
        border-bottom: 1px solid rgba(255, 255, 255, 0.05) !important;
      }
      body.op-v40-res-route .op-v40-res-root table tbody tr:hover td {
        background: rgba(245, 196, 81, 0.055) !important;
      }
    `;
    document.head.appendChild(s);
  }

  function enhanceResellersPage() {
    const main = document.querySelector("main, .ant-layout-content");
    if (!main) return;
    const sample = (main.textContent || "").slice(0, 650);
    const onRes = /\/resellers?(\/|$)/i.test(window.location.pathname) || /سیستم جامع مدیریت نمایندگان|آدرس ورود اختصاصی پنل نمایندگان|Reseller Management/i.test(sample);
    document.body.classList.toggle("op-v40-res-route", onRes);
    if (!onRes) return;

    const root =
      main.querySelector("[id*='reseller'], [class*='reseller-page'], [class*='resellers-page']") ||
      Array.from(main.children).find((ch) => ch.offsetHeight > 80 && ch.id !== "op-v22-sup-page") ||
      main;
    root.classList.add("op-v40-res-root");

    // Tag Hero, Portal URL box, KPI grid, Filter toolbar, and Main Surface
    const allBlocks = Array.from(root.querySelectorAll("div, section"));
    for (const el of allBlocks) {
      const txt = (el.textContent || "").trim();
      if (!txt) continue;

      if (!el.classList.contains("op-v40-res-hero") && /سیستم جامع مدیریت نمایندگان|Reseller Management/i.test(txt) && txt.length < 480 && !el.querySelector("table, input")) {
        if (el.parentElement === root || el.parentElement?.parentElement === root) {
          el.classList.add("op-v40-res-hero");
        }
      }
      if (!el.classList.contains("op-v40-res-portal") && /آدرس ورود اختصاصی پنل نمایندگان|Reseller Login URL|Reseller Portal/i.test(txt) && txt.length < 480 && !el.querySelector("table")) {
        if (!el.querySelector(".op-v40-res-portal")) {
          el.classList.add("op-v40-res-portal");
        }
      }
      if (!el.classList.contains("op-v40-res-toolbar") && el.querySelector("input") && /همه|فعال|منقضی|All|Active|Expired/.test(txt) && txt.length < 320 && !el.querySelector("table")) {
        if (!el.querySelector(".op-v40-res-toolbar")) {
          el.classList.add("op-v40-res-toolbar");
        }
      }
      const kids = Array.from(el.children).filter((c) => c.tagName === "DIV" || c.tagName === "SECTION");
      if (kids.length === 4 && !el.classList.contains("op-v40-res-kpi-grid")) {
        const isKpiRow = kids.every((k) => {
          const kt = (k.textContent || "").trim();
          return kt.length > 0 && kt.length < 110 && !k.querySelector("input, table, button");
        });
        if (isKpiRow) {
          el.classList.add("op-v40-res-kpi-grid");
          kids.forEach((k) => k.classList.add("op-v40-res-kpi"));
        }
      }
    }

    Array.from(root.children).forEach((ch) => {
      if (ch.tagName !== "DIV" && ch.tagName !== "SECTION") return;
      if (ch.classList.contains("op-v40-res-hero") || ch.classList.contains("op-v40-res-portal") || ch.classList.contains("op-v40-res-kpi-grid") || ch.classList.contains("op-v40-res-toolbar")) return;
      if (ch.querySelector(".op-v40-res-hero, .op-v40-res-kpi-grid")) return;
      ch.classList.add("op-v40-res-surface");
    });

    root.querySelectorAll("button").forEach((b) => {
      const t = (b.textContent || "").trim();
      if (/^(افزودن نماینده|نماینده جدید|Add Reseller|New Reseller)/i.test(t)) {
        b.classList.add("op-v40-res-btn-gold");
      }
    });
  }

  let t40 = null;
  function runV40(fast) {
    if (t40) clearTimeout(t40);
    t40 = setTimeout(() => {
      t40 = null;
      injectV40Style();
      enhanceResellersPage();
    }, fast ? 25 : 220);
  }

  // Cancel copy click on display-only External Proxy popup rows
  document.addEventListener("click", (ev) => {
    if (ev.target && ev.target.closest("#op-v29-ep-pop .op-ep-row")) {
      ev.stopImmediatePropagation();
      ev.preventDefault();
    }
  }, true);

  const pPush = history.pushState;
  history.pushState = function () { const r = pPush.apply(this, arguments); runV40(true); return r; };
  const pRep = history.replaceState;
  history.replaceState = function () { const r = pRep.apply(this, arguments); runV40(true); return r; };
  window.addEventListener("popstate", () => runV40(true));
  window.addEventListener("load", () => runV40(true));
  setTimeout(() => runV40(true), 100);
  setTimeout(() => runV40(false), 750);

  // v87 opt: removed redundant v40 full-body subtree observer
})();
/* === OP_V40_VIDEO_FIXES_END === */
/* === OP_V59_PRO_SUITE_START === */
(function () {
  if (window.__OP_V59_PRO_SUITE__) return;
  window.__OP_V59_PRO_SUITE__ = true;

  const STYLE_ID = "ov-v59-pro-suite-style";

  const state = {
    loaded: false,
    inbounds: [],
    clients: {},
    clientEmails: [],
    byPort: new Map(),
    byRemark: new Map(),
    epLinksCache: new Map(),
    epInflight: new Map(),
    preloadedImgs: new Set(),
    lastClickEmail: "",
    authToken: "",
    lastFetch: 0
  };

  // Capture Authorization header passively (fetch + XHR)
  if (!window.__opV59AuthHook) {
    window.__opV59AuthHook = true;
    const origFetch = window.fetch;
    if (typeof origFetch === "function") {
      window.fetch = function (input, init) {
        try {
          const h = init && init.headers;
          if (h) {
            const a = (typeof h.get === "function")
              ? (h.get("Authorization") || h.get("authorization"))
              : (h.Authorization || h.authorization);
            if (a && String(a).length > 10) state.authToken = String(a);
          }
        } catch (_) {}
        return origFetch.apply(this, arguments);
      };
    }
    const origSetHdr = XMLHttpRequest.prototype.setRequestHeader;
    XMLHttpRequest.prototype.setRequestHeader = function (k, v) {
      try {
        if (/^authorization$/i.test(String(k)) && String(v).length > 10) state.authToken = String(v);
      } catch (_) {}
      return origSetHdr.apply(this, arguments);
    };
  }

  function isFa() {
    const s = (document.querySelector("aside.ant-layout-sider .ant-menu")?.textContent || document.body?.innerText?.slice(0, 320) || "");
    return /نمای کلی|ورودی‌ها|کلاینت‌ها|تنظیمات پنل|نودها|ذخیره|بستن|ایجاد|کد QR|دامنه‌ها/.test(s);
  }

  function fmtNum(v, maxDec) {
    const n = parseFloat(v);
    if (!isFinite(n)) return "0";
    return Number(n.toFixed(typeof maxDec === "number" ? maxDec : 2)).toString();
  }

  function fmtGB(gb) {
    const n = parseFloat(gb);
    if (!isFinite(n) || n <= 0) return "0 GB";
    if (n < 1) return `${fmtNum(n * 1024, 0)} MB`;
    return `${fmtNum(n, 2)} GB`;
  }

  function fmtPerGbRate(m) {
    const n = parseFloat(m);
    if (!isFinite(n) || n <= 0) return "1 GB";
    if (n < 1) return `${fmtNum(n, 2)} GB (${fmtNum(n * 1024, 0)} MB)`;
    return `${fmtNum(n, 2)} GB`;
  }

  function apiHeaders(extra) {
    const h = Object.assign({ "X-OV-Panel-Path": window.location.pathname || "/" }, extra || {});
    if (state.authToken) h["Authorization"] = state.authToken;
    return h;
  }

  function ingestState(j) {
    if (!j || !j.ok) return;
    state.loaded = true;
    state.lastFetch = Date.now();
    state.inbounds = Array.isArray(j.inbounds) ? j.inbounds : [];
    state.clients = (j.clients && typeof j.clients === "object") ? j.clients : {};
    state.clientEmails = Array.isArray(j.client_emails) ? j.client_emails : [];
    state.byPort.clear();
    state.byRemark.clear();
    state.inbounds.forEach((it) => {
      if (it.port) {
        const p = String(it.port);
        if (!state.byPort.has(p)) state.byPort.set(p, []);
        state.byPort.get(p).push(it);
      }
      if (it.remark) state.byRemark.set(it.remark.trim(), it);
    });
  }

  function preloadQrImages(links) {
    if (!Array.isArray(links)) return;
    links.forEach((it) => {
      if (!it || !it.uri) return;
      const u = "/__ov_qr?d=" + encodeURIComponent(it.uri);
      if (state.preloadedImgs.has(u)) return;
      state.preloadedImgs.add(u);
      const im = new Image();
      im.decoding = "async";
      im.src = u;
    });
  }

  async function fetchEpLinks(email, force) {
    if (!email) return [];
    const hit = state.epLinksCache.get(email);
    if (!force && hit && (Date.now() - hit.ts) < 35000) return hit.links;
    if (!force && state.epInflight.has(email)) return state.epInflight.get(email);

    const p = (async () => {
      try {
        const r = await fetch("/__ov_multiplier?ep_email=" + encodeURIComponent(email), {
          credentials: "same-origin",
          headers: apiHeaders(),
          cache: "no-store"
        });
        if (r.ok) {
          const j = await r.json();
          if (j && j.ok && Array.isArray(j.links)) {
            state.epLinksCache.set(email, { ts: Date.now(), links: j.links });
            preloadQrImages(j.links);
            return j.links;
          }
        }
      } catch (_) {}
      return [];
    })().finally(() => { state.epInflight.delete(email); });

    state.epInflight.set(email, p);
    return p;
  }

  // Background pre-warm so External Proxy QR opens in 0ms!
  function prewarmVisibleClients() { /* v64: on-demand only for max speed */ }

  async function loadState(force) {
    if (!force && state.loaded && Date.now() - state.lastFetch < 10000) return state;
    try {
      const r = await fetch("/__ov_multiplier", { credentials: "same-origin", headers: apiHeaders(), cache: "no-store" });
      if (r.ok) {
        ingestState(await r.json());
        prewarmVisibleClients();
      }
    } catch (_) {}
    return state;
  }

  async function saveMultiplierSilent(payload) {
    try {
      const r = await fetch("/__ov_multiplier", {
        method: "POST",
        credentials: "same-origin",
        headers: apiHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify(payload)
      });
      if (r.ok) {
        ingestState(await r.json());
        renderSubtleActiveTags();
        return true;
      }
    } catch (_) {}
    return false;
  }

  function copyText(val, btn) {
    const fa = isFa();
    const ok = () => {
      if (!btn) return;
      const prev = btn.dataset.origLabel || btn.textContent;
      btn.dataset.origLabel = prev;
      btn.textContent = fa ? "✓ کپی شد" : "✓ Copied";
      btn.classList.add("is-ok");
      setTimeout(() => { btn.textContent = prev; btn.classList.remove("is-ok"); }, 1400);
    };
    const fb = () => {
      const ta = document.createElement("textarea");
      ta.value = val; ta.style.cssText = "position:fixed;opacity:0";
      document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove(); ok();
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(val).then(ok).catch(fb);
    } else fb();
  }

  function injectStyle() {
    let s = document.getElementById(STYLE_ID);
    if (s) {
      if (document.head.lastElementChild !== s) document.head.appendChild(s);
      return;
    }
    s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      /* =====================================================================
         1) HIDE BROKEN LIGHT-THEME SWITCH (DARK MODE LOCKED, ALL 6 ACCENTS KEPT)
         ===================================================================== */
      .op-v59-hide-theme-toggle { display: none !important; }

      /* =====================================================================
         2) SEAMLESS, EXECUTIVE REDESIGN FOR ADD/EDIT CLIENT & INBOUND MODALS
            (NO BLACK FOOTER STRIP, NO HARSH HEADER SEAM, COHESIVE GLASS UI)
         ===================================================================== */
      html body .ant-modal-mask,
      html body .ant-drawer-mask {
        background: rgba(5, 8, 16, 0.56) !important;
        backdrop-filter: none !important;
        -webkit-backdrop-filter: none !important;
      }

      html body .ant-modal .ant-modal-content.op-v59-pro-modal,
      html body .ant-drawer .ant-drawer-content.op-v59-pro-modal {
        position: relative !important;
        background:
          radial-gradient(circle at 90% 0%, rgba(56, 189, 248, 0.09), transparent 46%),
          radial-gradient(circle at 10% 100%, rgba(245, 196, 81, 0.06), transparent 48%),
          linear-gradient(170deg, #182032 0%, #121827 55%, #0f1422 100%) !important;
        border: 1px solid rgba(148, 163, 184, 0.16) !important;
        box-shadow:
          0 28px 76px rgba(0, 0, 0, 0.72),
          inset 0 1px 0 rgba(255, 255, 255, 0.09) !important;
        color: #f1f5f9 !important;
      }
      html body .ant-modal .ant-modal-content.op-v59-pro-modal {
        border-radius: 20px !important;
        padding: 0 !important;
        overflow: hidden !important;
      }
      html body .ant-modal .ant-modal-content.op-v59-pro-modal::before,
      html body .ant-drawer .ant-drawer-content.op-v59-pro-modal::before {
        content: "" !important;
        position: absolute !important;
        top: 0 !important; left: 10% !important; right: 10% !important; height: 2px !important;
        background: linear-gradient(90deg, transparent, #38bdf8 34%, #f5c451 68%, transparent) !important;
        opacity: 0.85 !important;
        pointer-events: none !important;
        z-index: 12 !important;
      }

      /* Seamless Top Header */
      html body .op-v59-pro-modal .ant-modal-header,
      html body .op-v59-pro-modal .ant-drawer-header {
        background: transparent !important;
        border-bottom: 1px solid rgba(255, 255, 255, 0.075) !important;
        padding: 15px 22px !important;
        margin: 0 !important;
      }
      html body .op-v59-pro-modal .ant-modal-title,
      html body .op-v59-pro-modal .ant-drawer-title {
        display: flex !important;
        align-items: center !important;
        gap: 10px !important;
        color: #ffffff !important;
        font-size: 15px !important;
        font-weight: 800 !important;
      }
      .op-v59-title-ico {
        width: 28px !important; height: 28px !important; border-radius: 9px !important;
        display: inline-flex !important; align-items: center !important; justify-content: center !important;
        background: rgba(56, 189, 248, 0.16) !important;
        border: 1px solid rgba(56, 189, 248, 0.36) !important;
        color: #7dd3fc !important; flex-shrink: 0 !important;
      }
      .op-v59-title-ico.is-client {
        background: rgba(245, 196, 81, 0.16) !important;
        border-color: rgba(245, 196, 81, 0.40) !important;
        color: #f7d273 !important;
      }
      html body .op-v59-pro-modal .ant-modal-close,
      html body .op-v59-pro-modal .ant-drawer-close {
        width: 30px !important; height: 30px !important; border-radius: 9px !important;
        background: rgba(255, 255, 255, 0.05) !important;
        border: 1px solid rgba(255, 255, 255, 0.09) !important;
        color: #cbd5e1 !important;
        display: inline-flex !important; align-items: center !important; justify-content: center !important;
        transition: all 0.15s ease !important;
      }
      html body .op-v59-pro-modal .ant-modal-close { top: 14px !important; inset-inline-end: 16px !important; }
      html body .op-v59-pro-modal .ant-modal-close:hover,
      html body .op-v59-pro-modal .ant-drawer-close:hover {
        background: rgba(244, 63, 94, 0.18) !important;
        border-color: rgba(251, 113, 133, 0.48) !important;
        color: #fda4af !important;
      }

      /* Sleek Translucent Pill Tab Bar (NO Heavy Black Bar!) */
      html body .op-v59-pro-modal .ant-tabs-nav {
        margin: 0 0 16px 0 !important;
        padding: 4px !important;
        border-radius: 13px !important;
        background: rgba(255, 255, 255, 0.038) !important;
        border: 1px solid rgba(255, 255, 255, 0.085) !important;
        box-shadow: none !important;
      }
      html body .op-v59-pro-modal .ant-tabs-nav::before { display: none !important; }
      html body .op-v59-pro-modal .ant-tabs-nav-list {
        width: 100% !important;
        justify-content: space-between !important;
        gap: 4px !important;
      }
      html body .op-v59-pro-modal .ant-tabs-tab {
        flex: 1 1 auto !important;
        justify-content: center !important;
        margin: 0 !important;
        padding: 7px 12px !important;
        border-radius: 9px !important;
        border: 1px solid transparent !important;
        color: rgba(203, 213, 225, 0.78) !important;
        font-size: 12.5px !important;
        font-weight: 600 !important;
        transition: all 0.16s ease !important;
      }
      html body .op-v59-pro-modal .ant-tabs-tab:hover {
        background: rgba(255, 255, 255, 0.055) !important;
        color: #ffffff !important;
      }
      html body .op-v59-pro-modal .ant-tabs-tab.ant-tabs-tab-active {
        background: linear-gradient(135deg, rgba(56, 189, 248, 0.22) 0%, rgba(37, 99, 235, 0.22) 100%) !important;
        border-color: rgba(96, 165, 250, 0.50) !important;
        box-shadow: 0 3px 12px rgba(37, 99, 235, 0.22), inset 0 1px 0 rgba(255, 255, 255, 0.14) !important;
      }
      html body .op-v59-pro-modal .ant-tabs-tab.ant-tabs-tab-active .ant-tabs-tab-btn {
        color: #e0f2fe !important;
        font-weight: 800 !important;
        text-shadow: none !important;
      }
      html body .op-v59-pro-modal .ant-tabs-ink-bar { display: none !important; }

      /* Body & Refined Inputs */
      html body .op-v59-pro-modal .ant-modal-body,
      html body .op-v59-pro-modal .ant-drawer-body {
        padding: 16px 22px 14px !important;
        scrollbar-width: thin !important;
        scrollbar-color: rgba(148, 163, 184, 0.25) transparent !important;
      }
      html body .op-v59-pro-modal .ant-modal-body::-webkit-scrollbar,
      html body .op-v59-pro-modal .ant-drawer-body::-webkit-scrollbar { width: 5px !important; }
      html body .op-v59-pro-modal .ant-modal-body::-webkit-scrollbar-thumb,
      html body .op-v59-pro-modal .ant-drawer-body::-webkit-scrollbar-thumb {
        background: rgba(148, 163, 184, 0.28) !important; border-radius: 99px !important;
      }
      html body .op-v59-pro-modal .ant-form-item { margin-bottom: 13px !important; }
      html body .op-v59-pro-modal .ant-form-item-label > label {
        color: #cbd5e1 !important; font-size: 12.5px !important; font-weight: 600 !important;
      }
      html body .op-v59-pro-modal .ant-input,
      html body .op-v59-pro-modal .ant-input-affix-wrapper,
      html body .op-v59-pro-modal .ant-input-number,
      html body .op-v59-pro-modal .ant-picker,
      html body .op-v59-pro-modal .ant-select .ant-select-selector {
        background: rgba(9, 13, 24, 0.72) !important;
        border: 1px solid rgba(148, 163, 184, 0.18) !important;
        border-radius: 10px !important;
        color: #f8fafc !important;
        min-height: 36px !important;
        box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.25) !important;
        transition: border-color 0.15s ease, box-shadow 0.15s ease !important;
      }
      html body .op-v59-pro-modal .ant-input-affix-wrapper .ant-input,
      html body .op-v59-pro-modal .ant-input-number .ant-input-number-input {
        background: transparent !important; border: none !important; box-shadow: none !important;
        min-height: 34px !important; color: #f8fafc !important;
      }
      html body .op-v59-pro-modal .ant-input:focus,
      html body .op-v59-pro-modal .ant-input-affix-wrapper-focused,
      html body .op-v59-pro-modal .ant-input-number-focused,
      html body .op-v59-pro-modal .ant-picker-focused,
      html body .op-v59-pro-modal .ant-select-focused .ant-select-selector {
        border-color: rgba(56, 189, 248, 0.75) !important;
        box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.15) !important;
      }
      html body .op-v59-pro-modal .ant-switch {
        background: rgba(148, 163, 184, 0.26) !important;
        border: 1px solid rgba(255, 255, 255, 0.10) !important;
      }
      html body .op-v59-pro-modal .ant-switch.ant-switch-checked {
        background: linear-gradient(135deg, #38bdf8 0%, #2563eb 100%) !important;
        border-color: rgba(125, 211, 252, 0.55) !important;
      }

      /* Seamless Footer (NO Harsh Black Box around ایجاد / انصراف!) */
      html body .op-v59-pro-modal .ant-modal-footer,
      html body .op-v59-pro-modal .ant-drawer-footer {
        background: transparent !important;
        border-top: 1px solid rgba(255, 255, 255, 0.075) !important;
        padding: 13px 22px 16px !important;
        margin: 0 !important;
        display: flex !important;
        align-items: center !important;
        justify-content: flex-end !important;
        gap: 10px !important;
      }
      html body .op-v59-pro-modal .ant-modal-footer .ant-btn,
      html body .op-v59-pro-modal .ant-drawer-footer .ant-btn {
        height: 38px !important;
        min-width: 96px !important;
        padding: 0 22px !important;
        border-radius: 11px !important;
        font-size: 13px !important;
        font-weight: 700 !important;
        transition: transform 0.14s ease, filter 0.14s ease, background 0.14s ease, box-shadow 0.14s ease !important;
      }
      html body .op-v59-pro-modal .ant-modal-footer .ant-btn-default,
      html body .op-v59-pro-modal .ant-drawer-footer .ant-btn-default {
        background: rgba(255, 255, 255, 0.055) !important;
        border: 1px solid rgba(255, 255, 255, 0.13) !important;
        color: #e2e8f0 !important;
      }
      html body .op-v59-pro-modal .ant-modal-footer .ant-btn-default:hover,
      html body .op-v59-pro-modal .ant-drawer-footer .ant-btn-default:hover {
        background: rgba(255, 255, 255, 0.11) !important;
        border-color: rgba(255, 255, 255, 0.22) !important;
        color: #ffffff !important;
      }
      html body .op-v59-pro-modal .ant-modal-footer .ant-btn-primary,
      html body .op-v59-pro-modal .ant-drawer-footer .ant-btn-primary {
        background: linear-gradient(135deg, #38bdf8 0%, #2563eb 100%) !important;
        border: 1px solid rgba(125, 211, 252, 0.48) !important;
        color: #ffffff !important;
        box-shadow: 0 6px 20px rgba(37, 99, 235, 0.36), inset 0 1px 0 rgba(255, 255, 255, 0.24) !important;
      }
      html body .op-v59-pro-modal .ant-modal-footer .ant-btn-primary:hover,
      html body .op-v59-pro-modal .ant-drawer-footer .ant-btn-primary:hover {
        transform: translateY(-1px) !important;
        filter: brightness(1.08) !important;
        box-shadow: 0 10px 24px rgba(37, 99, 235, 0.46) !important;
      }

      /* =====================================================================
         3) FULL-WIDTH MULTIPLIER BLOCK (ZERO EMPTY GAP IN 2-COLUMN CLIENT MODAL!)
         ===================================================================== */
      .op-v59-fullrow {
        grid-column: 1 / -1 !important;
        flex: 0 0 100% !important;
        max-width: 100% !important;
        width: 100% !important;
        margin: 2px 0 14px !important;
        padding: 12px 14px !important;
        border-radius: 14px !important;
        background: rgba(255, 255, 255, 0.03) !important;
        border: 1px solid rgba(148, 163, 184, 0.16) !important;
        display: flex !important;
        flex-direction: column !important;
        gap: 10px !important;
        box-sizing: border-box !important;
        transition: border-color 0.18s ease, background 0.18s ease !important;
      }
      .op-v59-fullrow.is-enabled {
        background:
          radial-gradient(circle at 95% 0%, rgba(245, 196, 81, 0.08), transparent 55%),
          rgba(12, 18, 32, 0.72) !important;
        border-color: rgba(245, 196, 81, 0.34) !important;
      }
      .op-v59-fr-top {
        display: flex !important;
        flex-wrap: wrap !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 10px !important;
      }
      .op-v59-fr-left {
        display: inline-flex !important;
        align-items: center !important;
        gap: 9px !important;
      }

      /* Horizontal Inbound Form Variant */
      .op-v59-mult-item .ant-form-item-label > label::after,
      .op-v59-calc-item .ant-form-item-label > label::after { content: none !important; display: none !important; }
      .op-v59-lbl-inner {
        display: inline-flex !important; align-items: center !important; gap: 5px !important;
        color: #cbd5e1 !important; font-size: 12.6px !important; font-weight: 700 !important;
      }
      .op-v59-q {
        width: 14px !important; height: 14px !important; border-radius: 50% !important;
        display: inline-flex !important; align-items: center !important; justify-content: center !important;
        border: 1px solid rgba(148, 163, 184, 0.48) !important; color: rgba(148, 163, 184, 0.88) !important;
        font-size: 9.5px !important; font-weight: 700 !important; cursor: help !important; line-height: 1 !important;
      }
      .op-v59-ctrl-bar { display: flex !important; flex-wrap: wrap !important; align-items: center !important; gap: 8px !important; min-height: 36px !important; }

      .op-v59-switch {
        position: relative !important; width: 44px !important; height: 22px !important; min-width: 44px !important;
        border-radius: 999px !important; border: 1px solid rgba(255, 255, 255, 0.14) !important;
        background: rgba(148, 163, 184, 0.28) !important; padding: 0 !important; cursor: pointer !important; flex-shrink: 0 !important;
        transition: all 0.18s ease !important;
      }
      .op-v59-switch::after {
        content: "" !important; position: absolute !important; top: 2px !important; left: 2px !important;
        width: 16px !important; height: 16px !important; border-radius: 50% !important;
        background: #ffffff !important; box-shadow: 0 2px 5px rgba(0, 0, 0, 0.35) !important;
        transition: transform 0.18s cubic-bezier(0.22, 1, 0.36, 1) !important;
      }
      .op-v59-switch.is-on {
        background: linear-gradient(135deg, #f5c451 0%, #eab308 60%, #d97706 100%) !important;
        border-color: rgba(254, 240, 138, 0.62) !important;
        box-shadow: 0 0 12px rgba(245, 196, 81, 0.32) !important;
      }
      .op-v59-switch.is-on::after { transform: translateX(22px) !important; }

      .op-v59-off-pill {
        display: inline-flex !important; align-items: center !important; height: 25px !important; padding: 0 10px !important;
        border-radius: 8px !important; background: rgba(148, 163, 184, 0.10) !important;
        border: 1px solid rgba(148, 163, 184, 0.20) !important; color: rgba(148, 163, 184, 0.92) !important;
        font-size: 11.4px !important; font-weight: 600 !important;
      }
      .op-v59-on-panel { display: inline-flex !important; flex-wrap: wrap !important; align-items: center !important; gap: 7px !important; }
      .op-v59-mult-host:not(.is-enabled) .op-v59-on-panel { display: none !important; }
      .op-v59-mult-host.is-enabled .op-v59-off-pill { display: none !important; }

      .op-v59-mult-inp {
        width: 82px !important; height: 34px !important; min-height: 34px !important; padding: 0 10px !important;
        border-radius: 9px !important; background: rgba(7, 11, 20, 0.88) !important;
        border: 1px solid rgba(245, 196, 81, 0.48) !important; color: #f8fafc !important;
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
        font-size: 13px !important; font-weight: 700 !important; direction: ltr !important; text-align: left !important; outline: none !important;
      }
      .op-v59-mult-inp:focus { border-color: #f5c451 !important; box-shadow: 0 0 0 3px rgba(245, 196, 81, 0.18) !important; }
      .op-v59-presets { display: inline-flex !important; align-items: center !important; gap: 4px !important; direction: ltr !important; }
      .op-v59-chip {
        height: 26px !important; padding: 0 8px !important; border-radius: 8px !important;
        background: rgba(255, 255, 255, 0.05) !important; border: 1px solid rgba(255, 255, 255, 0.11) !important;
        color: #cbd5e1 !important; font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important;
        font-size: 11px !important; font-weight: 700 !important; cursor: pointer !important;
        display: inline-flex !important; align-items: center !important; justify-content: center !important; user-select: none !important;
      }
      .op-v59-chip:hover, .op-v59-chip.act {
        background: rgba(245, 196, 81, 0.22) !important; border-color: rgba(245, 196, 81, 0.60) !important; color: #fae08c !important;
      }
      .op-v59-rate-tag {
        display: inline-flex !important; align-items: center !important; height: 24px !important; padding: 0 8px !important;
        border-radius: 7px !important; background: rgba(56, 189, 248, 0.12) !important;
        border: 1px solid rgba(56, 189, 248, 0.30) !important; color: #93c5fd !important;
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important; font-size: 11px !important; font-weight: 700 !important; direction: ltr !important;
      }

      /* Live Breakdown Card */
      .op-v59-calc-card {
        position: relative !important; overflow: hidden !important; padding: 11px 13px !important; border-radius: 12px !important;
        background: rgba(7, 11, 20, 0.72) !important; border: 1px solid rgba(56, 189, 248, 0.26) !important;
        display: flex !important; flex-direction: column !important; gap: 9px !important; box-sizing: border-box !important;
      }
      .op-v59-calc-card.is-hidden, .op-v59-calc-item.is-hidden { display: none !important; }
      .op-v59-calc-hd { display: flex !important; flex-wrap: wrap !important; align-items: center !important; justify-content: space-between !important; gap: 6px !important; }
      .op-v59-calc-ttl { display: inline-flex !important; align-items: center !important; gap: 6px !important; font-size: 11.8px !important; font-weight: 800 !important; color: #f8fafc !important; }
      .op-v59-calc-badge {
        display: inline-flex !important; align-items: center !important; height: 20px !important; padding: 0 8px !important;
        border-radius: 999px !important; background: rgba(245, 196, 81, 0.16) !important; border: 1px solid rgba(245, 196, 81, 0.45) !important;
        color: #fae08c !important; font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important; font-size: 10.6px !important; font-weight: 800 !important; direction: ltr !important;
      }
      .op-v59-calc-grid { display: grid !important; grid-template-columns: repeat(3, minmax(0, 1fr)) !important; gap: 8px !important; }
      .op-v59-kpi {
        padding: 7px 10px !important; border-radius: 10px !important;
        background: rgba(255, 255, 255, 0.035) !important; border: 1px solid rgba(255, 255, 255, 0.08) !important;
        display: flex !important; flex-direction: column !important; gap: 3px !important;
      }
      .op-v59-kpi.is-real { background: rgba(16, 185, 129, 0.09) !important; border-color: rgba(52, 211, 153, 0.34) !important; }
      .op-v59-kpi.is-extra { background: rgba(245, 196, 81, 0.08) !important; border-color: rgba(245, 196, 81, 0.30) !important; }
      .op-v59-kpi-k { font-size: 10.5px !important; color: rgba(203, 213, 225, 0.80) !important; font-weight: 600 !important; }
      .op-v59-kpi-v { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important; font-size: 12.8px !important; font-weight: 800 !important; color: #ffffff !important; direction: ltr !important; text-align: start !important; }
      .op-v59-kpi.is-real .op-v59-kpi-v { color: #6ee7b7 !important; }
      .op-v59-kpi.is-extra .op-v59-kpi-v { color: #fae08c !important; }
      .op-v59-calc-note {
        font-size: 11.4px !important; line-height: 1.65 !important; color: #cbd5e1 !important;
        padding: 7px 10px !important; border-radius: 9px !important;
        background: rgba(56, 189, 248, 0.07) !important; border-inline-start: 2.5px solid #38bdf8 !important;
      }
      .op-v59-calc-note b { color: #ffffff !important; font-weight: 800 !important; }
      .op-v59-calc-note .c-gold { color: #fae08c !important; font-weight: 800 !important; }
      .op-v59-calc-note .c-green { color: #6ee7b7 !important; font-weight: 800 !important; }
      .op-v59-active-tag {
        display: inline-flex !important; align-items: center !important; height: 19px !important; padding: 0 6px !important;
        margin: 0 5px !important; border-radius: 999px !important; background: rgba(245, 196, 81, 0.16) !important;
        border: 1px solid rgba(245, 196, 81, 0.46) !important; color: #f7d273 !important;
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important; font-size: 10.5px !important; font-weight: 700 !important;
        vertical-align: middle !important; pointer-events: none !important;
      }

      /* =====================================================================
         4) INSTANT COLLAPSIBLE ACCORDION FOR EXTERNAL PROXY QR CODES
            (MATCHES "اطلاعات سابسکریپشن" & "VLESS" ACCORDION BARS!)
         ===================================================================== */
      /* V60_QR_SCROLL_FIX */
      .op-v59-qr-host { max-height: 90vh !important; display: flex !important; flex-direction: column !important; overflow: hidden !important; }
      .op-v59-qr-host.op-v60-self-scroll { overflow-y: auto !important; display: block !important; scrollbar-width: thin !important; }
      .op-v60-qr-scrollbox {
        flex: 1 1 auto !important;
        min-height: 0 !important;
        max-height: calc(90vh - 110px) !important;
        overflow-y: auto !important;
        overflow-x: hidden !important;
        overscroll-behavior: contain !important;
        -webkit-overflow-scrolling: touch !important;
        scrollbar-width: thin !important;
        scrollbar-color: rgba(148, 163, 184, 0.35) transparent !important;
        padding-bottom: 10px !important;
      }
      .op-v60-qr-scrollbox::-webkit-scrollbar { width: 5px !important; }
      .op-v60-qr-scrollbox::-webkit-scrollbar-thumb { background: rgba(148, 163, 184, 0.35) !important; border-radius: 99px !important; }
      .op-v60-qr-scrollbox > *, .op-v60-qr-acc-sibling, .op-v59-epqr-acc { flex-shrink: 0 !important; }
      .op-v59-epqr-acc {
        margin: 8px 0 8px !important;
        border-radius: 13px !important;
        background: rgba(255, 255, 255, 0.04) !important;
        border: 1px solid rgba(255, 255, 255, 0.12) !important;
        overflow: hidden !important;
        width: 100% !important;
        box-sizing: border-box !important;
        transition: border-color 0.16s ease, background 0.16s ease !important;
      }
      .op-v59-epqr-acc.is-open {
        border-color: rgba(255, 255, 255, 0.22) !important;
        background: rgba(255, 255, 255, 0.055) !important;
      }
      .op-v59-epqr-trig {
        width: 100% !important;
        min-height: 44px !important;
        padding: 9px 14px !important;
        background: transparent !important;
        border: none !important;
        display: flex !important;
        align-items: center !important;
        justify-content: space-between !important;
        gap: 10px !important;
        cursor: pointer !important;
        color: #f8fafc !important;
        box-sizing: border-box !important;
      }
      .op-v59-epqr-trig:hover { background: rgba(255, 255, 255, 0.045) !important; }
      .op-v59-epqr-tleft { display: inline-flex !important; align-items: center !important; gap: 8px !important; font-size: 12.4px !important; font-weight: 800 !important; color: #f8fafc !important; }
      .op-v59-epqr-tright { display: inline-flex !important; align-items: center !important; gap: 8px !important; }
      .op-v59-epqr-cnt {
        display: inline-flex !important; align-items: center !important; height: 21px !important; padding: 0 8px !important;
        border-radius: 999px !important; background: rgba(52, 211, 153, 0.18) !important; border: 1px solid rgba(52, 211, 153, 0.45) !important;
        color: #6ee7b7 !important; font-size: 10.5px !important; font-weight: 800 !important; direction: ltr !important;
      }
      .op-v59-epqr-chev {
        display: inline-flex !important; align-items: center !important; justify-content: center !important;
        color: rgba(226, 232, 240, 0.78) !important; transition: transform 0.20s ease !important;
      }
      .op-v59-epqr-acc.is-open .op-v59-epqr-chev { transform: rotate(180deg) !important; }

      .op-v59-epqr-body {
        display: none !important;
        padding: 0 12px 12px !important;
        border-top: 1px solid rgba(255, 255, 255, 0.08) !important;
        flex-direction: column !important;
        gap: 10px !important;
      }
      .op-v59-epqr-acc.is-open .op-v59-epqr-body { display: flex !important; padding-top: 10px !important; }

      .op-v59-epqr-bar { display: flex !important; align-items: center !important; justify-content: space-between !important; gap: 8px !important; }
      .op-v59-epqr-sub { font-size: 11px !important; color: rgba(203, 213, 225, 0.78) !important; }
      .op-v59-epqr-copyall {
        height: 27px !important; padding: 0 11px !important; border-radius: 8px !important;
        background: rgba(245, 196, 81, 0.18) !important; border: 1px solid rgba(245, 196, 81, 0.48) !important;
        color: #fde68a !important; font-size: 11px !important; font-weight: 700 !important; cursor: pointer !important;
      }
      .op-v59-epqr-copyall.is-ok, .op-v59-epqr-copy.is-ok {
        background: rgba(16, 185, 129, 0.25) !important; border-color: rgba(52, 211, 153, 0.65) !important; color: #6ee7b7 !important;
      }
      .op-v59-epqr-grid { display: grid !important; grid-template-columns: repeat(2, minmax(0, 1fr)) !important; gap: 9px !important; width: 100% !important; }
      .op-v59-epqr-grid.is-single { grid-template-columns: 1fr !important; }
      .op-v59-epqr-card {
        padding: 9px !important; border-radius: 12px !important; background: rgba(0, 0, 0, 0.24) !important; border: 1px solid rgba(255, 255, 255, 0.11) !important;
        display: flex !important; flex-direction: column !important; align-items: center !important; gap: 7px !important; box-sizing: border-box !important;
      }
      .op-v59-epqr-top { width: 100% !important; display: flex !important; align-items: center !important; justify-content: space-between !important; gap: 5px !important; direction: ltr !important; }
      .op-v59-epqr-idx {
        height: 18px !important; padding: 0 6px !important; border-radius: 6px !important;
        background: rgba(52, 211, 153, 0.18) !important; border: 1px solid rgba(52, 211, 153, 0.44) !important; color: #6ee7b7 !important;
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important; font-size: 10px !important; font-weight: 800 !important; display: inline-flex !important; align-items: center !important; flex-shrink: 0 !important;
      }
      .op-v59-epqr-addr {
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important; font-size: 11px !important; font-weight: 700 !important;
        color: #f8fafc !important; overflow: hidden !important; text-overflow: ellipsis !important; white-space: nowrap !important;
      }
      .op-v59-epqr-imgbox {
        padding: 7px !important; border-radius: 11px !important; background: #ffffff !important;
        display: inline-flex !important; align-items: center !important; justify-content: center !important; cursor: zoom-in !important;
      }
      .op-v59-epqr-imgbox img { width: 136px !important; height: 136px !important; display: block !important; image-rendering: pixelated !important; }
      .op-v59-epqr-copy {
        width: 100% !important; height: 29px !important; border-radius: 8px !important;
        background: rgba(255, 255, 255, 0.10) !important; border: 1px solid rgba(255, 255, 255, 0.22) !important;
        color: #f8fafc !important; font-size: 11px !important; font-weight: 700 !important; cursor: pointer !important;
      }
      .op-v59-epqr-copy:hover { background: rgba(255, 255, 255, 0.20) !important; }
      #op-v59-qr-zoom {
        position: fixed !important; inset: 0 !important; background: rgba(4, 8, 17, 0.86) !important; backdrop-filter: blur(8px) !important;
        z-index: 99999999 !important; display: flex !important; flex-direction: column !important; align-items: center !important; justify-content: center !important;
        gap: 12px !important; padding: 20px !important; cursor: zoom-out !important;
      }
      #op-v59-qr-zoom .op-z-box { padding: 16px !important; border-radius: 18px !important; background: #ffffff !important; }
      #op-v59-qr-zoom img { width: min(300px, 78vw) !important; height: min(300px, 78vw) !important; display: block !important; image-rendering: pixelated !important; }
      #op-v59-qr-zoom .op-z-lbl {
        padding: 6px 14px !important; border-radius: 999px !important; background: rgba(15, 23, 42, 0.92) !important;
        border: 1px solid rgba(255, 255, 255, 0.25) !important; color: #f8fafc !important;
        font-family: ui-monospace, SFMono-Regular, Menlo, monospace !important; font-size: 13px !important; font-weight: 700 !important;
      }

      /* =====================================================================
         5) DOMAINS & SSL: SYMMETRIC 6-SLOT GRID + EXCLUSIVE BRANDING TAB
         ===================================================================== */
      .op-v59-dom-page {
        max-width: 1200px !important; margin: 4px auto 34px !important; padding: 0 6px !important;
        display: flex !important; flex-direction: column !important; gap: 13px !important; box-sizing: border-box !important;
      }
      .op-v59-dom-header {
        position: relative !important; overflow: hidden !important; padding: 15px 20px !important; border-radius: 18px !important;
        background: radial-gradient(circle at 8% 0%, rgba(56, 189, 248, 0.18), transparent 44%),
          radial-gradient(circle at 92% 100%, rgba(245, 196, 81, 0.14), transparent 48%),
          linear-gradient(155deg, rgba(22, 32, 52, 0.96) 0%, rgba(11, 17, 29, 0.98) 100%) !important;
        border: 1px solid rgba(56, 189, 248, 0.28) !important;
      }
      .op-v59-tab-btn { border-radius: 10px !important; font-weight: 700 !important; font-size: 12.2px !important; cursor: pointer !important; }
      .op-v59-tab-btn.is-active {
        background: linear-gradient(135deg, #38bdf8 0%, #2563eb 100%) !important; border: 1px solid rgba(125, 211, 252, 0.70) !important;
        color: #ffffff !important; -webkit-text-fill-color: #ffffff !important;
      }
      .op-v59-tab-btn.is-idle {
        background: rgba(255, 255, 255, 0.06) !important; border: 1px solid rgba(255, 255, 255, 0.14) !important;
        color: #cbd5e1 !important; -webkit-text-fill-color: #cbd5e1 !important;
      }
      .op-v59-ip-strip { padding: 10px 16px !important; border-radius: 13px !important; background: rgba(13, 20, 34, 0.88) !important; border: 1px solid rgba(56, 189, 248, 0.22) !important; }
      .op-v59-dom-grid { display: grid !important; grid-template-columns: repeat(2, minmax(0, 1fr)) !important; gap: 13px !important; width: 100% !important; align-items: stretch !important; }
      .op-v59-dom-card {
        --dc: #38bdf8; --dr: 56, 189, 248; position: relative !important; overflow: hidden !important;
        padding: 15px 17px !important; margin: 0 !important; border-radius: 16px !important;
        background: radial-gradient(circle at 92% 8%, rgba(var(--dr), 0.13), transparent 54%), linear-gradient(162deg, rgba(22, 32, 50, 0.95) 0%, rgba(12, 18, 30, 0.98) 100%) !important;
        border: 1px solid rgba(var(--dr), 0.30) !important; display: flex !important; flex-direction: column !important; justify-content: space-between !important; gap: 10px !important;
      }
      .op-v59-dom-card.role-reseller { --dc: #f5c451; --dr: 245, 196, 81; }
      .op-v59-dom-card.role-sub      { --dc: #34d399; --dr: 52, 211, 153; }
      .op-v59-dom-card.role-bot      { --dc: #a78bfa; --dr: 167, 139, 250; }
      .op-v59-dom-card.role-pay      { --dc: #fb923c; --dr: 251, 146, 60; }
      .op-v59-dom-card.role-panel    { --dc: #38bdf8; --dr: 56, 189, 248; }
      .op-v59-ssl-slot {
        position: relative !important; overflow: hidden !important; margin: 0 !important; padding: 14px 16px !important; border-radius: 16px !important;
        background: radial-gradient(circle at 90% 10%, rgba(16, 185, 129, 0.12), transparent 54%), linear-gradient(162deg, rgba(16, 23, 38, 0.96) 0%, rgba(8, 13, 24, 0.99) 100%) !important;
        border: 1px solid rgba(52, 211, 153, 0.30) !important; display: flex !important; flex-direction: column !important; justify-content: space-between !important; gap: 8px !important; min-height: 170px !important;
      }
      .op-v59-ssl-slot pre {
        flex: 1 1 auto !important; min-height: 112px !important; max-height: 175px !important; margin: 4px 0 0 !important;
        padding: 10px 12px !important; border-radius: 11px !important; background: #050912 !important; color: #6ee7b7 !important;
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important; font-size: 11.4px !important; direction: ltr !important; text-align: left !important; overflow: auto !important;
      }
      .op-v59-branding-view {
        border-radius: 18px !important; padding: 16px 18px !important;
        background: linear-gradient(165deg, rgba(20, 29, 48, 0.96) 0%, rgba(11, 16, 28, 0.99) 100%) !important;
        border: 1px solid rgba(168, 85, 247, 0.28) !important; box-sizing: border-box !important;
      }
      .op-v59-dom-page[data-op-v59-tab="domains"] .op-v59-branding-view { display: none !important; }
      .op-v59-dom-page[data-op-v59-tab="branding"] .op-v59-dom-only { display: none !important; }
      .op-v59-dom-page[data-op-v59-tab="branding"] .op-v59-branding-view { display: block !important; }

      /* =====================================================================
         6) COMPLETE MOBILE WEB RESPONSIVE ENGINE (ZERO CLIPPING / ZERO OVERFLOW)
         ===================================================================== */
      @media (max-width: 900px) {
        .op-v59-dom-grid { grid-template-columns: 1fr !important; }
      }

      @media (max-width: 768px) {
        html, body, #root, .ant-layout, .ant-layout-content, main {
          max-width: 100vw !important;
          overflow-x: clip !important;
          box-sizing: border-box !important;
        }
        main, .ant-layout-content {
          padding: 10px 9px 26px !important;
          margin: 0 !important;
        }

        /* Top Action Bar & Header: Clean Wrapping, Never Clipped */
        .ant-layout-header {
          padding: 6px 10px !important;
          height: auto !important;
          min-height: 50px !important;
          line-height: normal !important;
          flex-wrap: wrap !important;
          gap: 6px !important;
        }
        main .ant-space, .ant-layout-content .ant-space {
          flex-wrap: wrap !important;
          max-width: 100% !important;
        }

        /* Mobile Drawer Sidebar: Crisp Fit + Safe Language Popup */
        .ant-drawer-content-wrapper {
          max-width: min(86vw, 310px) !important;
        }
        .ant-drawer-body {
          padding: 10px 8px 18px !important;
          overflow-x: hidden !important;
        }
        .op-v23-lang-drawer,
        .op-v25-lang-wrap .op-v23-lang-drawer.op-v26-lang-overlay {
          position: fixed !important;
          left: 50% !important;
          right: auto !important;
          bottom: 18px !important;
          transform: translateX(-50%) !important;
          width: min(300px, calc(100vw - 24px)) !important;
          max-width: calc(100vw - 24px) !important;
          z-index: 99999 !important;
        }

        /* Cards, Stats, Toolbars & Filter Bars on Mobile */
        main .ant-card, .ant-layout-content .ant-card {
          border-radius: 14px !important;
          margin-bottom: 10px !important;
        }
        main .ant-card-body, .ant-layout-content .ant-card-body {
          padding: 12px 11px !important;
        }
        main .ant-card-head, .ant-layout-content .ant-card-head {
          padding: 0 12px !important;
          min-height: 44px !important;
        }
        main .ant-input-search,
        main .ant-input-affix-wrapper,
        .ant-layout-content .ant-input-search,
        .ant-layout-content .ant-input-affix-wrapper {
          max-width: 100% !important;
          min-width: 0 !important;
        }

        /* Responsive Tables: Smooth Touch Horizontal Scroll (Zero Squished Columns!) */
        main .ant-table-wrapper,
        .ant-layout-content .ant-table-wrapper,
        .op-v40-res-root table {
          max-width: 100% !important;
          overflow-x: auto !important;
          -webkit-overflow-scrolling: touch !important;
        }
        main .ant-table-content,
        main .ant-table-body {
          overflow-x: auto !important;
          -webkit-overflow-scrolling: touch !important;
        }
        main .ant-table table { width: 100% !important; min-width: 0 !important; max-width: 100% !important; }
        main .ant-table-thead > tr > th,
        main .ant-table-tbody > tr > td {
          padding: 7px 5px !important;
          white-space: normal !important;
          word-break: normal !important;
          font-size: 11.5px !important;
        }

        /* Modals on Mobile: Full Safe Viewport Width, Clean Scrollable Body, 50/50 Thumb Footer */
        html body .ant-modal {
          width: calc(100vw - 14px) !important;
          max-width: calc(100vw - 14px) !important;
          margin: 8px auto !important;
          top: 8px !important;
          padding-bottom: 12px !important;
        }
        html body .ant-modal .ant-modal-content.op-v59-pro-modal {
          border-radius: 16px !important;
        }
        html body .op-v59-pro-modal .ant-modal-header {
          padding: 12px 14px !important;
        }
        html body .op-v59-pro-modal .ant-modal-body {
          padding: 12px 13px !important;
          max-height: calc(100dvh - 138px) !important;
          overflow-y: auto !important;
          -webkit-overflow-scrolling: touch !important;
        }
        html body .op-v59-pro-modal .ant-modal-footer {
          padding: 10px 13px 13px !important;
          gap: 8px !important;
        }
        html body .op-v59-pro-modal .ant-modal-footer .ant-btn {
          flex: 1 1 0 !important;
          min-width: 0 !important;
          height: 40px !important;
          padding: 0 12px !important;
        }

        /* Scrollable Single-Line Tab Bar in Inbound/Client Modals (Never Breaks Ugly!) */
        html body .op-v59-pro-modal .ant-tabs-nav {
          padding: 4px !important;
          overflow-x: auto !important;
          -webkit-overflow-scrolling: touch !important;
        }
        html body .op-v59-pro-modal .ant-tabs-nav-list {
          flex-wrap: nowrap !important;
          min-width: max-content !important;
        }
        html body .op-v59-pro-modal .ant-tabs-tab {
          flex: 0 0 auto !important;
          padding: 6px 12px !important;
          font-size: 12px !important;
          white-space: nowrap !important;
        }

        /* Stack 2-Column Form Rows & Horizontal Labels Cleanly on Mobile */
        html body .op-v59-pro-modal .ant-row {
          row-gap: 2px !important;
        }
        html body .op-v59-pro-modal .ant-col-12,
        html body .op-v59-pro-modal .ant-col-xs-12,
        html body .op-v59-pro-modal .ant-col-sm-12,
        html body .op-v59-pro-modal .ant-col-md-12 {
          flex: 0 0 100% !important;
          max-width: 100% !important;
          width: 100% !important;
        }
        html body .op-v59-pro-modal .ant-form-item-row {
          flex-direction: column !important;
          align-items: stretch !important;
        }
        html body .op-v59-pro-modal .ant-form-item-label {
          flex: 0 0 auto !important;
          max-width: 100% !important;
          width: 100% !important;
          text-align: start !important;
          padding: 0 0 4px !important;
        }
        html body .op-v59-pro-modal .ant-form-item-control {
          flex: 0 0 auto !important;
          max-width: 100% !important;
          width: 100% !important;
        }

        /* Multiplier Breakdown & QR Gallery Responsive Grids on Mobile */
        .op-v59-calc-grid { grid-template-columns: 1fr !important; gap: 6px !important; }
        .op-v59-fullrow { padding: 10px 11px !important; }
        .op-v59-qr-host {
          max-width: calc(100vw - 16px) !important;
          width: calc(100vw - 16px) !important;
          max-height: 92dvh !important;
        }
        .op-v59-epqr-grid { grid-template-columns: repeat(2, minmax(0, 1fr)) !important; gap: 8px !important; }
        .op-v59-epqr-imgbox img { width: min(124px, 34vw) !important; height: min(124px, 34vw) !important; }

        /* Domains & SSL / Resellers / Sales Bot Pages on Mobile */
        .op-v59-dom-page { padding: 0 2px !important; gap: 10px !important; }
        .op-v59-dom-header, .op-v59-dom-card, .op-v59-ssl-slot, .op-v59-branding-view {
          padding: 12px 13px !important;
          border-radius: 14px !important;
        }
        .op-v40-res-hero, .op-v40-res-portal, .op-v40-res-toolbar, .op-v40-res-surface {
          padding: 12px !important;
          border-radius: 14px !important;
        }
        #op-v29-ep-pop {
          left: 50% !important;
          right: auto !important;
          transform: translateX(-50%) !important;
          width: min(320px, calc(100vw - 20px)) !important;
        }
      }

      @media (max-width: 420px) {
        .op-v59-epqr-grid { grid-template-columns: 1fr !important; }
        .op-v59-epqr-imgbox img { width: 150px !important; height: 150px !important; }
      }
    `;
    document.head.appendChild(s);
  }

  /* =========================================================================
     MODULE 1: FORCE DARK MODE & HIDE LIGHT-THEME TOGGLE
     ========================================================================= */
  let darkSwitchedOnce = false;
  function enforceDarkOnly() {
    try {
      for (let i = 0; i < localStorage.length; i++) {
        const k = localStorage.key(i) || "";
        if (!/theme|mode|appearance|dark|light/i.test(k)) continue;
        const v = (localStorage.getItem(k) || "").trim();
        if (v === "light" || v === '"light"') localStorage.setItem(k, v.startsWith('"') ? '"dark"' : "dark");
        else if (v === "false" && /dark/i.test(k)) localStorage.setItem(k, "true");
        else if (v === "true" && /light/i.test(k)) localStorage.setItem(k, "false");
      }
    } catch (_) {}

    const checkLight = () => {
      const a1 = (document.documentElement.getAttribute("data-theme") || "").toLowerCase();
      const a2 = (document.body?.getAttribute("data-theme") || "").toLowerCase();
      if (a1 === "light" || a2 === "light") return true;
      const el = document.querySelector(".ant-layout-content") || document.body;
      if (el) {
        const m = (getComputedStyle(el).backgroundColor || "").match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/);
        if (m && (0.299 * (+m[1]) + 0.587 * (+m[2]) + 0.114 * (+m[3])) > 165) return true;
      }
      return false;
    };

    const popScopes = document.querySelectorAll(".ant-popover, .ant-dropdown, body > div:not(#root)");
    popScopes.forEach((sc) => {
      if (!sc || sc.offsetHeight < 30 || sc.offsetWidth < 100) return;
      const walker = document.createTreeWalker(sc, NodeFilter.SHOW_TEXT, null);
      let n;
      while ((n = walker.nextNode())) {
        const t = (n.nodeValue || "").trim();
        if (!/^(تغییر تم پنل|تغییر تم|Panel Theme|Theme Mode|Light Mode|Dark Mode|تم روشن|حالت روشن)$/i.test(t)) continue;
        let row = n.parentElement;
        if (!row) continue;
        while (row && row.parentElement && row.parentElement !== sc) {
          const r = row.getBoundingClientRect();
          if (r.height >= 26 && r.height <= 68 && r.width >= 100 && r.width <= 360) {
            if (row.tagName === "BUTTON" || row.getAttribute("role") === "button" || row.onclick || getComputedStyle(row).cursor === "pointer") break;
            if (row.parentElement.getBoundingClientRect().height > 76) break;
          }
          row = row.parentElement;
        }
        if (row) {
          if (!darkSwitchedOnce && checkLight()) {
            darkSwitchedOnce = true;
            try { row.click(); } catch (_) {}
            setTimeout(() => row.classList.add("op-v59-hide-theme-toggle"), 80);
          } else {
            row.classList.add("op-v59-hide-theme-toggle");
          }
        }
      }
    });

    if (!darkSwitchedOnce && checkLight()) {
      const btn = Array.from(document.querySelectorAll("button, [role='switch']")).find((el) =>
        /تغییر تم|تم روشن|تم تیره|Dark Mode|Light Mode|Toggle Theme/i.test((el.getAttribute("aria-label") || "") + " " + (el.getAttribute("title") || "") + " " + (el.textContent || ""))
      );
      if (btn) { darkSwitchedOnce = true; try { btn.click(); } catch (_) {} }
      else if (!sessionStorage.getItem("op_v59_dark_reloaded")) {
        sessionStorage.setItem("op_v59_dark_reloaded", "1");
        window.location.reload();
      }
    } else if (!checkLight()) {
      try { sessionStorage.removeItem("op_v59_dark_reloaded"); } catch (_) {}
    }
  }

  /* =========================================================================
     MODULE 2: SEAMLESS INBOUND & CLIENT MODALS + FULL-WIDTH MULTIPLIER (NO GAP!)
     ========================================================================= */
  function getVisibleModals() {
    const raw = Array.from(document.querySelectorAll(".ant-modal-content, .ant-drawer-content, [role='dialog']"));
    return raw.filter((el) => {
      if (!el || !document.contains(el)) return false;
      if (!el.classList.contains("ant-modal-content") && !el.classList.contains("ant-drawer-content")) {
        if (el.querySelector(".ant-modal-content, .ant-drawer-content")) return false;
      }
      const cs = getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden" || cs.opacity === "0") return false;
      const r = el.getBoundingClientRect();
      return r.width > 220 && r.height > 140;
    });
  }

  function findFieldByRegex(scope, includeRe, excludeRe) {
    const antItems = Array.from(scope.querySelectorAll(".ant-form-item"));
    for (const item of antItems) {
      if (item.closest(".op-v59-mult-host, .op-v59-calc-item")) continue;
      const lblEl = item.querySelector(".ant-form-item-label, label");
      if (!lblEl) continue;
      const txt = (lblEl.textContent || "").trim();
      if (includeRe.test(txt) && (!excludeRe || !excludeRe.test(txt))) return item;
    }
    const labels = Array.from(scope.querySelectorAll("label"));
    for (const lb of labels) {
      if (lb.closest(".op-v59-mult-host, .op-v59-calc-item")) continue;
      const txt = (lb.textContent || "").trim();
      if (includeRe.test(txt) && (!excludeRe || !excludeRe.test(txt))) {
        let box = lb.parentElement;
        if (box && !box.querySelector("input, select, textarea") && box.parentElement && box.parentElement.querySelector("input, select, textarea")) box = box.parentElement;
        if (box && box !== scope) return box;
      }
    }
    return null;
  }

  function findInputEl(container) {
    return container ? container.querySelector("input:not([type='hidden']):not([type='checkbox']):not([type='radio'])") : null;
  }
  function findInputValue(container) {
    const inp = findInputEl(container);
    return inp ? String(inp.value || "").trim() : "";
  }

  function classifyDialog(scope) {
    const inputs = scope.querySelectorAll("input, textarea, select, .ant-select");
    if (inputs.length < 2) return null;
    const titleEl = scope.querySelector(".ant-modal-title, .ant-drawer-title, h1, h2, h3");
    const title = (titleEl ? titleEl.textContent : "").trim();
    const bodyTxt = (scope.textContent || "");
    const path = window.location.pathname;
    if (/حذف|تأیید حذف|QR|کیوآر|لینک اشتراک|کد QR|Delete|Confirm/i.test(title) && inputs.length < 3) return null;

    const hasPort = !!findFieldByRegex(scope, /پورت|\bport\b|порт|منفذ|端口|puerto|puerto|porte/i, /فوروارد|forward|external|پروکسی|proxy|fallback|مقصد|dest/i) ||
      !!scope.querySelector("input[name*='port' i], input[id*='port' i]");
    const hasProto = !!findFieldByRegex(scope, /پروتکل|\bprotocol\b/i) || /\b(VLESS|VMess|Trojan|Shadowsocks|Hysteria|TUIC)\b/i.test(bodyTxt);
    const hasEmail = !!findFieldByRegex(scope, /ایمیل|نام کاربری|نام کلاینت|شناسه کاربر|\bemail\b|\busername\b|почта|бүрэлд|بريد|e-posta|邮箱|用户|correo|benutzer/i) ||
      !!scope.querySelector("input[name*='email' i], input[id*='email' i]");
    const hasClientSignals = /UUID|Sub\s*ID|شناسه اشتراک|محدودیت\s*IP|Limit\s*IP|HWID|کلاینت|Client/i.test(bodyTxt);

    if (/ورودی|اینباند|Inbound|Подключен|Входящ|وارد|Gelen|入站|Entrant/i.test(title) && !/کلاینت|کاربر|Client|Клиент|عميل|Müşteri|用户|客户/i.test(title)) return "inbound";
    if (/کلاینت|کاربر|Client|Клиент|عميل|Müşteri|用户|客户/i.test(title)) return "client";
    if (hasPort && hasProto) return "inbound";
    if (hasEmail && hasClientSignals && !hasPort) return "client";
    if (/\/inbounds(\/|$)/i.test(path) && (hasPort || hasProto)) return "inbound";
    if (/\/clients(\/|$)/i.test(path) && (hasEmail || hasClientSignals)) return "client";
    return null;
  }

  function addTitleBadge() { /* v73: keep React modal title untouched */ }

  function renderBreakdown(cardEl, isOn, multRaw, totalGbRaw, fa) {
    if (!cardEl) return;
    const wrapItem = cardEl.closest(".op-v59-calc-item");
    const m = parseFloat(multRaw);
    const validM = isFinite(m) && m > 0 ? m : 1;
    if (!isOn || !isFinite(m) || m <= 0) {
      cardEl.classList.add("is-hidden");
      if (wrapItem) wrapItem.classList.add("is-hidden");
      return;
    }
    cardEl.classList.remove("is-hidden");
    if (wrapItem) wrapItem.classList.remove("is-hidden");

    const total = parseFloat(String(totalGbRaw || "0").replace(/,/g, "").trim());
    const hasCap = isFinite(total) && total > 0;
    const mStr = fmtNum(validM, 2);
    const pctDiff = fmtNum((validM - 1) * 100, 1);

    if (!hasCap) {
      const sample100 = fmtGB(100 * validM);
      cardEl.innerHTML =
        '<div class="op-v59-calc-hd">' +
          `<span class="op-v59-calc-ttl">⚡ ${fa ? `محاسبه زنده ضریب ×${mStr}` : `Live Multiplier ×${mStr}`}</span>` +
          `<span class="op-v59-calc-badge">1 GB → ${mStr} GB</span>` +
        '</div>' +
        '<div class="op-v59-calc-grid">' +
          `<div class="op-v59-kpi"><span class="op-v59-kpi-k">${fa ? "ترافیک کل" : "Total Limit"}</span><span class="op-v59-kpi-v">${fa ? "نامحدود (∞)" : "Unlimited"}</span></div>` +
          `<div class="op-v59-kpi is-real"><span class="op-v59-kpi-k">${fa ? "مصرف هر 1 گیگ" : "Per 1 GB Real"}</span><span class="op-v59-kpi-v">${fmtPerGbRate(validM)}</span></div>` +
          `<div class="op-v59-kpi is-extra"><span class="op-v59-kpi-k">${fa ? "هر 100 گیگ واقعی" : "Per 100 GB Real"}</span><span class="op-v59-kpi-v">${sample100}</span></div>` +
        '</div>' +
        `<div class="op-v59-calc-note">${fa
          ? `ترافیک کل نامحدود است. با ضریب <span class="c-gold">×${mStr}</span>، هر <b>1 گیگ</b> مصرف واقعی معادل <span class="c-green">${fmtPerGbRate(validM)}</span> محاسبه می‌شود (مثلاً هر 100 گیگ واقعی = <b>${sample100}</b>).`
          : `Quota unlimited. At <span class="c-gold">×${mStr}</span>, each <b>1 GB</b> counts as <span class="c-green">${fmtPerGbRate(validM)}</span>.`
        }</div>`;
      return;
    }

    const realCap = total / validM;
    const deltaGb = Math.abs(total - realCap);
    const totalStr = fmtGB(total), realStr = fmtGB(realCap), deltaStr = fmtGB(deltaGb), perGb = fmtPerGbRate(validM);
    const thirdLabel = Math.abs(validM - 1) < 0.001
      ? (fa ? "تغییر ضریب" : "Delta")
      : (validM >= 1 ? (fa ? `اثر ضریب (+${pctDiff}%)` : `Multiplier (+${pctDiff}%)`) : (fa ? `حجم هدیه (${pctDiff}%)` : `Bonus (${pctDiff}%)`));

    const noteHtml = fa
      ? (validM > 1.0001
          ? `از <b>${totalStr}</b> ترافیک کل با ضریب <span class="c-gold">×${mStr}</span>، هر <b>1 گیگ</b> مصرف واقعی معادل <span class="c-gold">${perGb}</span> کم می‌شود؛ یعنی کاربر با مصرف واقعی <span class="c-green">${realStr}</span> روی سرور به سقف ${totalStr} می‌رسد (<b>${deltaStr}</b> اثر ضریب).`
          : (validM < 0.9999
              ? `از <b>${totalStr}</b> ترافیک کل با ضریب <span class="c-gold">×${mStr}</span>، هر <b>1 گیگ</b> مصرف واقعی فقط <span class="c-gold">${perGb}</span> کم می‌شود؛ سقف مصرف واقعی کاربر روی سرور <span class="c-green">${realStr}</span> خواهد بود.`
              : `ضریب روی <b>×1</b> است؛ هر <b>1 گیگ</b> مصرف واقعی دقیقاً <b>1 گیگ</b> کم می‌کند.`))
      : `Out of <b>${totalStr}</b> at <span class="c-gold">×${mStr}</span>, each <b>1 GB</b> counts as <span class="c-gold">${perGb}</span> → max real server usage is <span class="c-green">${realStr}</span>.`;

    cardEl.innerHTML =
      '<div class="op-v59-calc-hd">' +
        `<span class="op-v59-calc-ttl">⚡ ${fa ? `تحلیل دقیق ترافیک با ضریب ×${mStr}` : `Quota Breakdown (×${mStr})`}</span>` +
        `<span class="op-v59-calc-badge">1 GB → ${mStr} GB</span>` +
      '</div>' +
      '<div class="op-v59-calc-grid">' +
        `<div class="op-v59-kpi"><span class="op-v59-kpi-k">${fa ? "حجم کل پنل" : "Panel Quota"}</span><span class="op-v59-kpi-v">${totalStr}</span></div>` +
        `<div class="op-v59-kpi is-real"><span class="op-v59-kpi-k">${fa ? "سقف واقعی روی سرور" : "Real Server Cap"}</span><span class="op-v59-kpi-v">${realStr}</span></div>` +
        `<div class="op-v59-kpi is-extra"><span class="op-v59-kpi-k">${thirdLabel}</span><span class="op-v59-kpi-v">${deltaStr}</span></div>` +
      '</div>' +
      `<div class="op-v59-calc-note">${noteHtml}</div>`;
  }

  function wireMultControls(hostEl, initEnabled, initVal, fa) {
    const sw = hostEl.querySelector(".op-v59-switch");
    const inp = hostEl.querySelector(".op-v59-mult-inp");
    const rateTag = hostEl.querySelector(".op-v59-rate-tag");
    let onChangeCb = null;

    const syncUI = (isOn, val) => {
      hostEl.classList.toggle("is-enabled", !!isOn);
      sw.classList.toggle("is-on", !!isOn);
      sw.setAttribute("aria-checked", isOn ? "true" : "false");
      if (val !== undefined && val !== null) inp.value = String(val);
      const n = parseFloat(inp.value);
      rateTag.textContent = (isFinite(n) && n > 0) ? `1GB → ${fmtNum(n, 2)}GB` : "1GB → 1GB";
      hostEl.querySelectorAll(".op-v59-chip").forEach((c) => {
        c.classList.toggle("act", !!isOn && Math.abs(parseFloat(c.dataset.v) - n) < 0.005);
      });
      if (typeof onChangeCb === "function") onChangeCb();
    };

    const getState = () => {
      const enabled = sw.classList.contains("is-on");
      return { enabled, multiplier: enabled ? (parseFloat(inp.value) || 1.0) : 1.0 };
    };

    sw.addEventListener("click", (ev) => {
      ev.preventDefault(); ev.stopPropagation();
      const nextOn = !sw.classList.contains("is-on");
      hostEl.dataset.userEdited = "1";
      if (nextOn && (!parseFloat(inp.value) || Math.abs(parseFloat(inp.value) - 1) < 0.005)) inp.value = "1.1";
      syncUI(nextOn);
      if (nextOn) setTimeout(() => { try { inp.focus(); inp.select(); } catch (_) {} }, 20);
    });
    inp.addEventListener("input", () => { hostEl.dataset.userEdited = "1"; syncUI(true); });
    hostEl.querySelectorAll(".op-v59-chip").forEach((c) => {
      c.addEventListener("click", (ev) => { ev.preventDefault(); ev.stopPropagation(); hostEl.dataset.userEdited = "1"; syncUI(true, c.dataset.v); });
    });

    return { wrap: hostEl, sw, inp, syncUI, getState, setOnChange: (fn) => { onChangeCb = fn; } };
  }

  // Full-width unified block for 2-column modals (Add/Edit Client) -> ZERO empty gap on left!
  function buildFullWidthMultBlock(initEnabled, initVal, fa) {
    const presets = [1.1, 1.2, 1.5, 2, 3];
    const displayVal = initEnabled ? fmtNum(initVal, 2) : "1.1";
    const tip = fa ? "ضریب محاسبه ترافیک — خاموش = عادی (×1) | روشن = ضرب مصرف واقعی در ضریب" : "Traffic Multiplier";

    const box = document.createElement("div");
    box.className = "op-v59-fullrow op-v59-mult-host" + (initEnabled ? " is-enabled" : "");
    box.dir = fa ? "rtl" : "ltr";
    box.innerHTML =
      '<div class="op-v59-fr-top">' +
        '<div class="op-v59-fr-left">' +
          `<span class="op-v59-lbl-inner" title="${tip}"><span>${fa ? "ضریب ترافیک" : "Traffic Multiplier"}</span><span class="op-v59-q">?</span></span>` +
          `<button type="button" role="switch" aria-checked="${initEnabled ? "true" : "false"}" class="op-v59-switch${initEnabled ? " is-on" : ""}"></button>` +
          `<span class="op-v59-off-pill">${fa ? "خاموش (عادی ×1)" : "Off (Normal 1x)"}</span>` +
        '</div>' +
        '<div class="op-v59-on-panel">' +
          `<input type="number" class="op-v59-mult-inp" step="0.05" min="0.1" max="100" value="${displayVal}" placeholder="1.1" />` +
          '<div class="op-v59-presets">' +
            presets.map((p) => `<span role="button" class="op-v59-chip${initEnabled && Math.abs(p - initVal) < 0.005 ? " act" : ""}" data-v="${p}">×${p}</span>`).join("") +
          '</div>' +
          `<span class="op-v59-rate-tag">1GB → ${displayVal}GB</span>` +
        '</div>' +
      '</div>' +
      `<div class="op-v59-calc-card${initEnabled ? "" : " is-hidden"}"></div>`;

    const ctrl = wireMultControls(box, initEnabled, initVal, fa);
    ctrl.calcCard = box.querySelector(".op-v59-calc-card");
    return ctrl;
  }

  // Horizontal aligned AntD row for 1-column horizontal forms (Add/Edit Inbound)
  function cloneRowClasses(anchorItem) {
    const cleanItemCls = anchorItem
      ? anchorItem.className.replace(/\bant-form-item-has-\S+/g, "").replace(/\bant-form-item-with-help\b/g, "").trim()
      : "ant-form-item";
    return {
      cleanItemCls: cleanItemCls || "ant-form-item",
      rowCls: anchorItem?.querySelector(".ant-form-item-row")?.className || "ant-row ant-form-item-row",
      lblColCls: anchorItem?.querySelector(".ant-form-item-label")?.className || "ant-col ant-form-item-label",
      ctrlColCls: anchorItem?.querySelector(".ant-form-item-control")?.className || "ant-col ant-form-item-control"
    };
  }

  function buildAlignedInboundMultField(anchorItem, initEnabled, initVal, fa) {
    const { cleanItemCls, rowCls, lblColCls, ctrlColCls } = cloneRowClasses(anchorItem);
    const presets = [1.1, 1.2, 1.5, 2, 3];
    const displayVal = initEnabled ? fmtNum(initVal, 2) : "1.1";
    const tip = fa ? "ضریب محاسبه ترافیک — خاموش = عادی (×1) | روشن = ضرب مصرف واقعی در ضریب" : "Traffic Multiplier";

    const wrap = document.createElement("div");
    wrap.className = cleanItemCls + " op-v59-mult-item op-v59-mult-host" + (initEnabled ? " is-enabled" : "");
    wrap.innerHTML =
      `<div class="${rowCls}">` +
        `<div class="${lblColCls}"><label class="op-v59-lbl-inner" title="${tip}"><span>${fa ? "ضریب" : "Multiplier"}</span><span class="op-v59-q">?</span></label></div>` +
        `<div class="${ctrlColCls}"><div class="ant-form-item-control-input"><div class="ant-form-item-control-input-content"><div class="op-v59-ctrl-bar">` +
          `<button type="button" role="switch" aria-checked="${initEnabled ? "true" : "false"}" class="op-v59-switch${initEnabled ? " is-on" : ""}"></button>` +
          `<span class="op-v59-off-pill">${fa ? "خاموش (عادی ×1)" : "Off (Normal 1x)"}</span>` +
          '<div class="op-v59-on-panel">' +
            `<input type="number" class="op-v59-mult-inp" step="0.05" min="0.1" max="100" value="${displayVal}" placeholder="1.1" />` +
            '<div class="op-v59-presets">' + presets.map((p) => `<span role="button" class="op-v59-chip${initEnabled && Math.abs(p - initVal) < 0.005 ? " act" : ""}" data-v="${p}">×${p}</span>`).join("") + '</div>' +
            `<span class="op-v59-rate-tag">1GB → ${displayVal}GB</span>` +
          '</div>' +
        `</div></div></div></div>` +
      '</div>';
    return wireMultControls(wrap, initEnabled, initVal, fa);
  }

  function buildAlignedBreakdownRow(anchorItem, fa) {
    const { cleanItemCls, rowCls, lblColCls, ctrlColCls } = cloneRowClasses(anchorItem);
    const wrap = document.createElement("div");
    wrap.className = cleanItemCls + " op-v59-calc-item is-hidden";
    wrap.innerHTML =
      `<div class="${rowCls}"><div class="${lblColCls}"></div><div class="${ctrlColCls}">` +
      `<div class="ant-form-item-control-input"><div class="ant-form-item-control-input-content"><div class="op-v59-calc-card is-hidden" dir="${fa ? "rtl" : "ltr"}"></div></div></div>` +
      '</div></div>';
    return { wrap, card: wrap.querySelector(".op-v59-calc-card") };
  }

  function bindTrafficSync(scope, trafficItem, field, calcCard, fa) {
    const readTotal = () => findInputValue(trafficItem);
    const refresh = () => {
      const st = field.getState();
      renderBreakdown(calcCard, st.enabled, st.multiplier, readTotal(), fa);
    };
    field.setOnChange(refresh);
    refresh();
    if (trafficItem) {
      const tInp = findInputEl(trafficItem);
      if (tInp) ["input", "change", "keyup"].forEach((ev) => tInp.addEventListener(ev, refresh));
      trafficItem.addEventListener("click", () => { setTimeout(refresh, 25); setTimeout(refresh, 110); });
    }
    let lastSig = "";
    const iv = setInterval(() => {
      if (!document.contains(calcCard) || !document.contains(scope)) { clearInterval(iv); return; }
      const st = field.getState();
      const sig = `${st.enabled ? 1 : 0}|${st.multiplier}|${readTotal()}`;
      if (sig !== lastSig) { lastSig = sig; refresh(); }
    }, 180);
    return refresh;
  }

  function enhanceModals() {
    const modals = getVisibleModals();
    if (!modals.length) return;
    const fa = isFa();

    modals.forEach((scope) => {
      const kind = classifyDialog(scope);
      if (!kind) return;
      scope.dataset.opV59Wired = "1"; /* v82: keep native Over-Panel modal theme & tabs untouched */
      addTitleBadge(scope, kind);
      if (scope.querySelector(".op-v59-mult-host")) return;

      const form = scope.querySelector("form") || scope.querySelector(".ant-modal-body, .ant-drawer-body") || scope;

      if (kind === "inbound") {
        const portItem = findFieldByRegex(scope, /پورت|\bport\b/i, /فوروارد|forward|external|پروکسی|proxy|fallback|مقصد|dest/i) ||
          (scope.querySelector("input[name*='port' i], input[id*='port' i]")?.closest(".ant-form-item") || null);
        const remItem = findFieldByRegex(scope, /^(نام|توضیحات|عنوان|ریمارک|\bremark\b|\bname\b)$/i) ||
          findFieldByRegex(scope, /توضیحات|عنوان|ریمارک|\bremark\b/i);
        const totalItem = findFieldByRegex(scope, /ترافیک کل|حجم کل|ترافیک|\btotal\b/i, /بازنشانی|reset/i);
        const anchor = (portItem && portItem.parentElement) ? portItem : ((totalItem && totalItem.parentElement) ? totalItem : form.querySelector(".ant-form-item"));

        const matchInbound = () => {
          const p = findInputValue(portItem) || (scope.querySelector("input[name*='port' i], input[id*='port' i]")?.value || "").trim();
          const rem = findInputValue(remItem);
          if (p && state.byPort.has(p)) { const cs = state.byPort.get(p); return cs.find((x) => rem && x.remark === rem) || cs[0]; }
          if (rem && state.byRemark.has(rem)) return state.byRemark.get(rem);
          for (const i of scope.querySelectorAll("input")) {
            const v = String(i.value || "").trim();
            if (v && state.byRemark.has(v)) return state.byRemark.get(v);
            if (/^\d{2,5}$/.test(v) && state.byPort.has(v)) return state.byPort.get(v)[0];
          }
          return null;
        };

        const m0 = matchInbound();
        const hasSaved = scope.dataset.opV59On !== undefined;
        const initOn = hasSaved ? (scope.dataset.opV59On === "1") : (!!m0 && Math.abs(Number(m0.multiplier || 1) - 1) > 0.001);
        const initVal = hasSaved ? parseFloat(scope.dataset.opV59Val || "1.1") : (m0 ? Number(m0.multiplier || 1) : 1.1);

        const field = buildAlignedInboundMultField(anchor, initOn, initVal, fa);
        if (anchor && anchor.parentElement) anchor.parentElement.insertBefore(field.wrap, anchor);
        else form.appendChild(field.wrap);

        const calcAnchor = (totalItem && totalItem.parentElement) ? totalItem : field.wrap;
        const { wrap: calcWrap, card: calcCard } = buildAlignedBreakdownRow(calcAnchor, fa);
        if (calcAnchor && calcAnchor.parentElement) calcAnchor.parentElement.insertBefore(calcWrap, calcAnchor.nextSibling);
        else form.appendChild(calcWrap);

        const refreshCalc = bindTrafficSync(scope, totalItem, field, calcCard, fa);
        const saveDraft = () => { const st = field.getState(); scope.dataset.opV59On = st.enabled ? "1" : "0"; scope.dataset.opV59Val = String(st.multiplier); refreshCalc(); };
        field.sw.addEventListener("click", saveDraft);
        field.inp.addEventListener("input", saveDraft);
        field.wrap.querySelectorAll(".op-v59-chip").forEach((c) => c.addEventListener("click", saveDraft));

        const hydrate = () => {
          if (field.wrap.dataset.userEdited === "1" || scope.dataset.opV59On !== undefined) return;
          const m = matchInbound();
          if (m) { const on = Math.abs(Number(m.multiplier || 1) - 1) > 0.001; field.syncUI(on, on ? fmtNum(m.multiplier, 2) : "1.1"); }
        };
        if (!state.loaded) loadState(false).then(hydrate);
        setTimeout(hydrate, 90); setTimeout(hydrate, 280);

        const clearDraft = () => { delete scope.dataset.opV59On; delete scope.dataset.opV59Val; };
        const persistInbound = () => {
          const st = field.getState();
          const m = matchInbound();
          const livePort = parseInt(findInputValue(portItem) || (scope.querySelector("input[name*='port' i], input[id*='port' i]")?.value || "0"), 10) || 0;
          const payload = { target_type: "inbound", target_id: m ? m.id : 0, port: livePort, remark: findInputValue(remItem), enabled: st.enabled, multiplier: st.enabled ? st.multiplier : 1.0 };
          clearDraft();
          setTimeout(() => { saveMultiplierSilent(payload); }, m ? 260 : 850);
          if (!m) setTimeout(() => { saveMultiplierSilent(payload); }, 1800);
        };
        scope.querySelectorAll(".ant-modal-close, .ant-drawer-close, .ant-modal-footer .ant-btn-default, .ant-drawer-footer .ant-btn-default").forEach((b) => { if (b.dataset.opV59Clr !== "1") { b.dataset.opV59Clr = "1"; b.addEventListener("click", clearDraft); } });
        Array.from(scope.querySelectorAll("button")).filter((b) => !b.closest(".op-v59-mult-host") && /ذخیره|ایجاد|افزودن|ثبت|تأیید|تایید|Save|Create|Update|Add|Submit|OK/i.test((b.textContent || "").trim()))
          .forEach((btn) => { if (btn.dataset.opV59Hook !== "1") { btn.dataset.opV59Hook = "1"; btn.addEventListener("click", persistInbound, true); } });
        if (form.tagName === "FORM" && form.dataset.opV59Hook !== "1") { form.dataset.opV59Hook = "1"; form.addEventListener("submit", persistInbound, true); }

      } else if (kind === "client") {
        const emailItem = findFieldByRegex(scope, /ایمیل|نام کاربری|نام کلاینت|شناسه کاربر|\bemail\b|\busername\b/i) ||
          (scope.querySelector("input[name*='email' i], input[id*='email' i]")?.closest(".ant-form-item") || null);
        const trafficItem = findFieldByRegex(scope, /سقف حجم|ترافیک کل|حجم کل|محدودیت حجم|حجم|ترافیک|total\s*gb|traffic/i, /بازنشانی|reset|مصرف|used/i);

        const getEmail = () => {
          const direct = findInputValue(emailItem);
          if (direct) return direct;
          const ei = scope.querySelector("input[name*='email' i], input[id*='email' i]");
          if (ei && ei.value.trim()) return ei.value.trim();
          const firstTxt = scope.querySelector("form input[type='text'], .ant-modal-body input[type='text']");
          return firstTxt ? firstTxt.value.trim() : "";
        };

        const em0 = getEmail();
        const existingM = (em0 && state.clients[em0]) ? Number(state.clients[em0]) : 1.0;
        const hasSaved = scope.dataset.opV59On !== undefined;
        const initOn = hasSaved ? (scope.dataset.opV59On === "1") : (Math.abs(existingM - 1) > 0.001);
        const initVal = hasSaved ? parseFloat(scope.dataset.opV59Val || "1.1") : (initOn ? existingM : 1.1);

        // Full-width unified multiplier + breakdown block -> ZERO empty column gap beside ایمیل!
        const field = buildFullWidthMultBlock(initOn, initVal, fa);

        // v73 safe placement: mount inside modal/drawer body OUTSIDE React <form> reconciliation
        const safeHost = scope.querySelector(".ant-modal-body, .ant-drawer-body") || form;
        safeHost.appendChild(field.wrap);

        const refreshCalc = bindTrafficSync(scope, trafficItem, field, field.calcCard, fa);
        const saveDraft = () => { const st = field.getState(); scope.dataset.opV59On = st.enabled ? "1" : "0"; scope.dataset.opV59Val = String(st.multiplier); refreshCalc(); };
        field.sw.addEventListener("click", saveDraft);
        field.inp.addEventListener("input", saveDraft);
        field.wrap.querySelectorAll(".op-v59-chip").forEach((c) => c.addEventListener("click", saveDraft));

        const hydrateC = () => {
          if (field.wrap.dataset.userEdited === "1" || scope.dataset.opV59On !== undefined) return;
          const em = getEmail();
          const mv = (em && state.clients[em]) ? Number(state.clients[em]) : 1.0;
          const on = Math.abs(mv - 1) > 0.001;
          field.syncUI(on, on ? fmtNum(mv, 2) : "1.1");
        };
        if (!state.loaded) loadState(false).then(hydrateC);
        setTimeout(hydrateC, 90); setTimeout(hydrateC, 280);

        const clearDraft = () => { delete scope.dataset.opV59On; delete scope.dataset.opV59Val; };
        const persistClient = () => {
          const st = field.getState();
          const em = getEmail();
          clearDraft();
          if (!em) return;
          setTimeout(() => { saveMultiplierSilent({ target_type: "client", email: em, enabled: st.enabled, multiplier: st.enabled ? st.multiplier : 1.0 }); }, 350);
        };
        scope.querySelectorAll(".ant-modal-close, .ant-drawer-close, .ant-modal-footer .ant-btn-default, .ant-drawer-footer .ant-btn-default").forEach((b) => { if (b.dataset.opV59Clr !== "1") { b.dataset.opV59Clr = "1"; b.addEventListener("click", clearDraft); } });
        Array.from(scope.querySelectorAll("button")).filter((b) => !b.closest(".op-v59-mult-host") && /ذخیره|ایجاد|افزودن|ثبت|تأیید|تایید|Save|Create|Update|Add|Submit|OK/i.test((b.textContent || "").trim()))
          .forEach((btn) => { if (btn.dataset.opV59Hook !== "1") { btn.dataset.opV59Hook = "1"; btn.addEventListener("click", persistClient, true); } });
        if (form.tagName === "FORM" && form.dataset.opV59Hook !== "1") { form.dataset.opV59Hook = "1"; form.addEventListener("submit", persistClient, true); }
      }
    });
  }

  function renderSubtleActiveTags() {
    if (!/\/inbounds(\/|$)/i.test(window.location.pathname) || !state.inbounds.some((x) => Math.abs(Number(x.multiplier || 1) - 1) > 0.001)) return;
    const main = document.querySelector("main, .ant-layout-content");
    if (!main) return;
    state.inbounds.forEach((inb) => {
      const m = Number(inb.multiplier || 1);
      const isCustom = Math.abs(m - 1) > 0.001;
      const existing = main.querySelector(`.op-v59-active-tag[data-iid="${inb.id}"]`);
      if (!isCustom) { if (existing) existing.remove(); return; }
      const lbl = `×${fmtNum(m, 2)}`;
      if (existing) { if (existing.textContent !== lbl) existing.textContent = lbl; return; }
      const rem = (inb.remark || "").trim();
      if (!rem) return;
      const walker = document.createTreeWalker(main, NodeFilter.SHOW_TEXT, null);
      let n;
      while ((n = walker.nextNode())) {
        if ((n.nodeValue || "").trim() === rem) {
          const p = n.parentElement;
          if (p && p.parentElement && !p.closest(".ant-modal, .ant-drawer, input, textarea")) {
            const tag = document.createElement("span");
            tag.className = "op-v59-active-tag";
            tag.dataset.iid = String(inb.id);
            tag.textContent = lbl;
            p.parentElement.insertBefore(tag, p.nextSibling);
            break;
          }
        }
      }
    });
  }

  /* =========================================================================
     MODULE 3: INSTANT COLLAPSIBLE EXTERNAL PROXY QR ACCORDION
     ========================================================================= */
  function detectRowEmail(target) {
    if (!target || !target.closest) return "";
    const row = target.closest("tr, .ant-table-row, [class*='client'], [class*='card']");
    if (!row) return "";
    const txt = (row.textContent || "");
    const sorted = [...state.clientEmails].sort((a, b) => b.length - a.length);
    return sorted.find((em) => em && txt.includes(em)) || "";
  }

  // Prefetch on hover/pointerdown so opening QR is INSTANT (0ms)!
  document.addEventListener("pointerdown", (ev) => {
    const em = detectRowEmail(ev.target);
    if (em) { state.lastClickEmail = em; fetchEpLinks(em, false); }
  }, true);
  /* v64: mouseover prefetch removed for zero hover lag */

  function openZoom(src, label) {
    const old = document.getElementById("op-v59-qr-zoom");
    if (old) old.remove();
    const z = document.createElement("div");
    z.id = "op-v59-qr-zoom";
    z.innerHTML = `<div class="op-z-box"><img src="${src}" alt="QR" /></div><div class="op-z-lbl">${label}</div>`;
    z.addEventListener("click", () => z.remove());
    document.body.appendChild(z);
  }

  function findQrModalCard() {
    const scopes = document.querySelectorAll(".ant-modal-content, #op-v23-qrm, [role='dialog'], body > div:not(#root)");
    for (const sc of scopes) {
      if (!sc || sc.classList.contains("op-v59-epqr-acc")) continue;
      const sr = sc.getBoundingClientRect();
      if (sr.width < 220 || sr.height < 90) continue;
      const txt = sc.textContent || "";
      if (!/کد\s*QR|QR\s*Code/i.test(txt) || !/اطلاعات\s*سابسکریپشن|Subscription|VLESS|VMess|Trojan|OVER-PANEL/i.test(txt)) continue;
      // Walk down or return tightest card matching modal bounds
      if (sr.width <= 760 && sr.height <= window.innerHeight * 0.96) return sc;
      const inner = Array.from(sc.querySelectorAll("div")).find((d) => {
        if (d.closest(".op-v59-epqr-acc")) return false;
        const r = d.getBoundingClientRect();
        if (r.width < 260 || r.width > 760 || r.height < 100 || r.height > window.innerHeight * 0.96) return false;
        const dt = d.textContent || "";
        return /کد\s*QR|QR\s*Code/i.test(dt) && /اطلاعات\s*سابسکریپشن|Subscription|VLESS|VMess|Trojan|OVER-PANEL/i.test(dt) && parseFloat(getComputedStyle(d).borderRadius) >= 10;
      });
      if (inner) return inner;
    }
    return null;
  }
  function findQrAccordionContainer(cardEl) {
    const findLeaf = (rx) => {
      const w = document.createTreeWalker(cardEl, NodeFilter.SHOW_TEXT, null);
      let n;
      while ((n = w.nextNode())) {
        const t = (n.nodeValue || "").trim();
        if (t && t.length <= 100 && rx.test(t) && n.parentElement && !n.parentElement.closest(".op-v59-epqr-acc")) {
          return n.parentElement;
        }
      }
      return null;
    };
    const subEl = findLeaf(/اطلاعات\s*سابسکریپشن|Subscription\s*Info/i);
    const vlessEl = findLeaf(/\b(VLESS|VMess|Trojan|Shadowsocks|TUIC|Hysteria)\b/i);

    if (subEl && vlessEl) {
      const ancs = (el) => {
        const arr = [];
        let c = el;
        while (c && c !== cardEl.parentElement) { arr.push(c); c = c.parentElement; }
        return arr;
      };
      const a1 = ancs(subEl);
      const a2 = new Set(ancs(vlessEl));
      const lca = a1.find((el) => a2.has(el));
      if (lca && cardEl.contains(lca)) {
        let subItem = subEl;
        while (subItem && subItem.parentElement !== lca) subItem = subItem.parentElement;
        let vlessItem = vlessEl;
        while (vlessItem && vlessItem.parentElement !== lca) vlessItem = vlessItem.parentElement;
        return { container: lca, subItem, afterNode: vlessItem };
      }
    }

    const scrollBody = Array.from(cardEl.querySelectorAll("div")).find((d) => {
      if (d.closest(".op-v59-epqr-acc")) return false;
      const cs = getComputedStyle(d);
      return (cs.overflowY === "auto" || cs.overflowY === "scroll") && d.getBoundingClientRect().height >= 50;
    });
    if (scrollBody) return { container: scrollBody, subItem: null, afterNode: null };
    return { container: cardEl, subItem: null, afterNode: null };
  }

  function mountCollapsibleEpQr(cardEl, items) {
    if (!cardEl || !items || !items.length) return;
    if (cardEl.querySelector(".op-v59-epqr-acc") || document.querySelector(".op-v59-epqr-acc")) return;
    const fa = isFa();

    const loc = findQrAccordionContainer(cardEl);
    const targetBox = loc.container || cardEl;

    // Ensure the true middle container scrolls smoothly so ALL 3 accordions remain reachable when open together!
    cardEl.classList.add("op-v59-qr-host");
    if (targetBox === cardEl) {
      cardEl.classList.add("op-v60-self-scroll");
    } else {
      // Find existing scrollable ancestor between targetBox and cardEl, or make targetBox itself scrollable
      let scroller = null;
      let cur = targetBox;
      while (cur && cur !== cardEl) {
        const oy = getComputedStyle(cur).overflowY;
        if (oy === "auto" || oy === "scroll") { scroller = cur; break; }
        cur = cur.parentElement;
      }
      if (!scroller) scroller = targetBox;
      scroller.classList.add("op-v60-qr-scrollbox");
      if (loc.subItem) loc.subItem.classList.add("op-v60-qr-acc-sibling");
      if (loc.afterNode) loc.afterNode.classList.add("op-v60-qr-acc-sibling");
    }

    const acc = document.createElement("div");
    acc.className = "op-v59-epqr-acc";
    acc.dir = fa ? "rtl" : "ltr";

    const allLinks = items.map((x) => x.uri).join("\n");
    acc.innerHTML =
      '<button type="button" class="op-v59-epqr-trig" aria-expanded="false">' +
        `<span class="op-v59-epqr-tleft"><span>🌐 ${fa ? "کدهای QR آی‌پی‌های External Proxy" : "External Proxy QR Codes"}</span></span>` +
        '<span class="op-v59-epqr-tright">' +
          `<span class="op-v59-epqr-cnt">${items.length} IP</span>` +
          '<span class="op-v59-epqr-chev"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg></span>' +
        '</span>' +
      '</button>' +
      '<div class="op-v59-epqr-body">' +
        '<div class="op-v59-epqr-bar">' +
          `<span class="op-v59-epqr-sub">${fa ? "برای بزرگ‌نمایی روی هر QR کلیک کنید" : "Tap any QR to zoom"}</span>` +
          `<button type="button" class="op-v59-epqr-copyall">${fa ? "کپی همه لینک‌ها" : "Copy All"}</button>` +
        '</div>' +
        `<div class="op-v59-epqr-grid${items.length === 1 ? " is-single" : ""}"></div>` +
      '</div>';

    const trig = acc.querySelector(".op-v59-epqr-trig");
    trig.addEventListener("click", (ev) => {
      ev.preventDefault(); ev.stopPropagation();
      const open = acc.classList.toggle("is-open");
      trig.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) {
        setTimeout(() => {
          try { acc.scrollIntoView({ behavior: "smooth", block: "nearest" }); } catch (_) {}
        }, 45);
      }
    });

    acc.querySelector(".op-v59-epqr-copyall").addEventListener("click", (ev) => {
      ev.stopPropagation();
      copyText(allLinks, ev.currentTarget);
    });

    const grid = acc.querySelector(".op-v59-epqr-grid");
    items.forEach((it, idx) => {
      const addr = `${it.dest}:${it.port}`;
      const qrUrl = "/__ov_qr?d=" + encodeURIComponent(it.uri);
      const c = document.createElement("div");
      c.className = "op-v59-epqr-card";
      c.innerHTML =
        `<div class="op-v59-epqr-top"><span class="op-v59-epqr-idx">#${idx + 1}</span><span class="op-v59-epqr-addr" title="${addr}">${addr}</span></div>` +
        `<div class="op-v59-epqr-imgbox" title="${fa ? "کلیک برای بزرگ‌نمایی" : "Click to zoom"}"><img src="${qrUrl}" alt="QR ${addr}" decoding="async" /></div>` +
        `<button type="button" class="op-v59-epqr-copy">${fa ? "کپی لینک" : "Copy Link"}</button>`;
      c.querySelector(".op-v59-epqr-imgbox").addEventListener("click", (ev) => { ev.stopPropagation(); openZoom(qrUrl, addr); });
      c.querySelector(".op-v59-epqr-copy").addEventListener("click", (ev) => { ev.stopPropagation(); copyText(it.uri, ev.currentTarget); });
      grid.appendChild(c);
    });

    if (loc.afterNode && loc.afterNode.parentNode === targetBox) {
      targetBox.insertBefore(acc, loc.afterNode.nextSibling);
    } else if (targetBox === cardEl) {
      const footer = Array.from(cardEl.children).find((ch) => /OVER-PANEL/i.test((ch.textContent || "").trim()) && ch.getBoundingClientRect().height < 64);
      if (footer && footer.parentNode === cardEl) cardEl.insertBefore(acc, footer);
      else cardEl.appendChild(acc);
    } else {
      targetBox.appendChild(acc);
    }
  }
  async function scanQrModalImmediate() {
    const cardEl = findQrModalCard();
    if (!cardEl || cardEl.querySelector(".op-v59-epqr-acc") || cardEl.dataset.opV59Busy === "1") return;
    cardEl.dataset.opV59Busy = "1";
    try {
      const modalTxt = (cardEl.textContent || "");
      const sorted = [...state.clientEmails].sort((a, b) => b.length - a.length);
      let email = sorted.find((em) => em && modalTxt.includes(em)) || state.lastClickEmail || "";
      if (!email) {
        const tokens = modalTxt.match(/\b([a-zA-Z0-9][a-zA-Z0-9._@-]{2,48})\b/g) || [];
        email = tokens.find((w) => !/^(QR|VLESS|VMess|Trojan|OVER|PANEL|Direct|TCP|UDP|WS|gRPC|Happ|TLS|HTTPS?|8443|\d+)$/i.test(w)) || "";
      }
      if (!email && !state.loaded) {
        await loadState(false);
        const sorted2 = [...state.clientEmails].sort((a, b) => b.length - a.length);
        email = sorted2.find((em) => em && modalTxt.includes(em)) || (state.clientEmails.length === 1 ? state.clientEmails[0] : "");
      }
      if (email) {
        // Check instant memory cache FIRST (0ms!) before hitting network
        const cached = state.epLinksCache.get(email);
        if (cached && cached.links.length) {
          mountCollapsibleEpQr(cardEl, cached.links);
        } else {
          const links = await fetchEpLinks(email, false);
          if (links.length >= 1) mountCollapsibleEpQr(cardEl, links);
        }
      }
    } finally {
      setTimeout(() => { delete cardEl.dataset.opV59Busy; }, 350);
    }
  }

  /* =========================================================================
     MODULE 4: DOMAINS & SSL (6-SLOT SYMMETRIC GRID + EXCLUSIVE BRANDING TAB)
     ========================================================================= */
  function roleForCard(t) {
    if (/نمایندگی|Reseller/i.test(t)) return "role-reseller";
    if (/لینک\s*اشتراک|Subscription|\bSub\b/i.test(t)) return "role-sub";
    if (/ربات\s*فروش|Sales\s*Bot/i.test(t)) return "role-bot";
    if (/درگاه\s*پرداخت|OverPay|Payment/i.test(t)) return "role-pay";
    return "role-panel";
  }

  function enhanceDomainsPage(doc, rootEl) {
    if (!doc || !rootEl) return;
    if (!/مرکز دامنه‌ها|ثبت دامنه و دریافت SSL|Nginx\s*&\s*Let's\s*Encrypt/i.test((rootEl.textContent || "").slice(0, 1800))) return;
    const page = Array.from(rootEl.children).find((c) => c.offsetHeight > 120 && c.id !== "op-v22-sup-page") || rootEl;
    page.classList.add("op-v59-dom-page");

    const btns = Array.from(page.querySelectorAll("button, a, [role='tab'], [role='button']"));
    const btnDom = btns.find((b) => /دامنه‌ها و SSL|Domains?\s*&\s*SSL/i.test((b.textContent || "").trim()));
    const btnBrand = btns.find((b) => /برندینگ و شخصی‌سازی|Sub\s*Branding/i.test((b.textContent || "").trim()));
    if (btnDom) {
      let hd = btnDom.parentElement;
      while (hd && hd.parentElement && hd.parentElement !== page) hd = hd.parentElement;
      if (hd && hd !== page) hd.classList.add("op-v59-dom-header");
    }

    const submitBtns = Array.from(page.querySelectorAll("button")).filter((b) => /ثبت دامنه و دریافت SSL|صدور.*SSL|Issue.*SSL/i.test((b.textContent || "").trim()));
    let cardsGrid = null;
    if (submitBtns.length >= 2) {
      const anc = (el) => { const arr = []; let c = el; while (c && c !== page) { arr.push(c); c = c.parentElement; } return arr; };
      const a0 = anc(submitBtns[0]), a1 = new Set(anc(submitBtns[1]));
      cardsGrid = a0.find((el) => a1.has(el)) || null;
      if (cardsGrid && cardsGrid !== page) {
        cardsGrid.classList.add("op-v59-dom-grid", "op-v59-dom-only");
        Array.from(cardsGrid.children).forEach((ch) => {
          if (!ch.classList.contains("op-v59-ssl-slot") && /ثبت دامنه و دریافت SSL|صدور.*SSL/i.test(ch.textContent || "")) {
            ch.classList.add("op-v59-dom-card", roleForCard(ch.textContent || ""));
          }
        });
      }
    }

    const sslPre = Array.from(page.querySelectorAll("pre")).find((p) => {
      const box = p.closest("div, section");
      return box && /SSL Output|Let's Encrypt|Nginx/i.test(box.textContent || "");
    });
    if (sslPre && cardsGrid) {
      let sslBox = sslPre.parentElement;
      while (sslBox && sslBox.parentElement && sslBox.parentElement !== page && sslBox.parentElement !== cardsGrid && !/Nginx\s*&\s*Let's\s*Encrypt/i.test(sslBox.textContent || "")) sslBox = sslBox.parentElement;
      if (sslBox && sslBox !== page && !sslBox.contains(cardsGrid)) {
        sslBox.classList.add("op-v59-ssl-slot");
        if (sslBox.parentElement !== cardsGrid) cardsGrid.appendChild(sslBox);
      }
    }

    Array.from(page.querySelectorAll("div, section")).forEach((el) => {
      if (el.classList.contains("op-v59-dom-header") || (cardsGrid && cardsGrid.contains(el))) return;
      const t = (el.textContent || "").trim();
      if (/آی‌پی سرور برای رکورد\s*A|Server IP for A record/i.test(t) && t.length < 220 && el.offsetHeight < 80) el.classList.add("op-v59-ip-strip", "op-v59-dom-only");
    });

    const brandSignal = Array.from(page.querySelectorAll("div, section, h2, h3, h4")).find((el) =>
      !el.classList.contains("op-v59-dom-header") && !(cardsGrid && cardsGrid.contains(el)) &&
      (el.textContent || "").trim().length < 180 && /لوگو، نام و تنظیمات ظاهری|پیش‌نمایش زنده موبایل|تنظیمات پایه برند|ذخیره و اعمال در ساب/i.test((el.textContent || "").trim())
    );
    if (brandSignal) {
      let br = brandSignal;
      while (br.parentElement && br.parentElement !== page) {
        const par = br.parentElement;
        if ((cardsGrid && (par === cardsGrid || par.contains(cardsGrid))) || par.classList.contains("op-v59-dom-header")) break;
        br = par;
      }
      if (br && br !== page && (!cardsGrid || !br.contains(cardsGrid))) br.classList.add("op-v59-branding-view");
    }

    const setTab = (tab) => {
      page.dataset.opV59Tab = tab;
      if (btnDom) { btnDom.classList.add("op-v59-tab-btn"); btnDom.classList.toggle("is-active", tab === "domains"); btnDom.classList.toggle("is-idle", tab !== "domains"); }
      if (btnBrand) { btnBrand.classList.add("op-v59-tab-btn"); btnBrand.classList.toggle("is-active", tab === "branding"); btnBrand.classList.toggle("is-idle", tab !== "branding"); }
      const scroller = document.querySelector("main, .ant-layout-content");
      if (scroller && scroller.scrollTop > 20) scroller.scrollTop = 0;
      if (window.scrollY > 20) window.scrollTo({ top: 0, behavior: "instant" });
    };
    if (btnDom && btnBrand && page.dataset.opV59TabsBound !== "1") {
      page.dataset.opV59TabsBound = "1";
      setTab(page.dataset.opV59Tab || "domains");
      btnDom.addEventListener("click", (ev) => { ev.preventDefault(); ev.stopPropagation(); setTab("domains"); }, true);
      btnBrand.addEventListener("click", (ev) => { ev.preventDefault(); ev.stopPropagation(); enhanceDomainsPage(doc, rootEl); setTab("branding"); }, true);
    } else if (page.dataset.opV59Tab) setTab(page.dataset.opV59Tab);
  }

  function runAll() {
    injectStyle();
    enforceDarkOnly();
    enhanceModals();
    renderSubtleActiveTags();
    scanQrModalImmediate();
    const main = document.querySelector("main, .ant-layout-content");
    if (main) {
      enhanceDomainsPage(document, main);
      main.querySelectorAll("iframe").forEach((fr) => {
        try { if (fr.contentDocument && fr.contentDocument.body) enhanceDomainsPage(fr.contentDocument, fr.contentDocument.body); } catch (_) {}
      });
    }
  }

  let tm59 = null;
  function hasAnyModalOpen() {
    const els = document.querySelectorAll(".ant-modal-content, .ant-drawer-content, [role='dialog']");
    for (const el of els) {
      const r = el.getBoundingClientRect();
      if (r.width > 200 && r.height > 110) {
        const cs = getComputedStyle(el);
        if (cs.display !== "none" && cs.visibility !== "hidden" && cs.opacity !== "0") return true;
      }
    }
    return false;
  }
  window.__opV64ModalOpen = hasAnyModalOpen;

  function hideEpPopIfModalOpen() {
    if (hasAnyModalOpen()) {
      const pop = document.getElementById("op-v29-ep-pop");
      if (pop) pop.classList.remove("is-open");
    }
  }

  function runFast() {
    injectStyle();
    hideEpPopIfModalOpen();
    if (hasAnyModalOpen()) enhanceModals();
    scanQrModalImmediate();
    renderSubtleActiveTags();
    // Only check Domains page when actually on Domains/SSL view (zero main.textContent on dashboard/clients!)
    const p = window.location.pathname || "";
    if (/domain|ssl|brand/i.test(p) || document.querySelector(".op-v59-dom-page, iframe[src*='domain']")) {
      const main = document.querySelector("main, .ant-layout-content");
      if (main) enhanceDomainsPage(document, main);
    } else {
      const main = document.querySelector("main, .ant-layout-content");
      const firstH = main && main.querySelector("h1, h2, h3");
      if (firstH && /مرکز دامنه‌ها|دامنه‌ها و SSL/i.test(firstH.textContent || "")) {
        enhanceDomainsPage(document, main);
      }
    }
  }

  function kick(delay) {
    if (tm59) clearTimeout(tm59);
    tm59 = setTimeout(() => { tm59 = null; runFast(); }, delay || 120);
  }

  // Guard against synthetic (non-user) .click() closing an open form modal
  window.addEventListener("click", (ev) => {
    if (ev.isTrusted) return;
    const t = ev.target;
    if (!t || !t.closest) return;
    if (!document.querySelector("[data-op-v59-wired='1']")) return;
    const isClose = !!t.closest(".ant-modal-close, .ant-drawer-close, .ant-modal-mask, .ant-drawer-mask") || t.classList.contains("ant-modal-wrap");
    if (isClose) {
      ev.preventDefault();
      ev.stopImmediatePropagation();
    }
  }, true);

  const pPush = history.pushState;
  history.pushState = function () { const r = pPush.apply(this, arguments); kick(160); return r; };
  window.addEventListener("popstate", () => kick(160));
  window.addEventListener("load", () => { loadState(true); enforceDarkOnly(); runFast(); });
  document.addEventListener("click", (ev) => {
    if (ev.isTrusted && ev.clientY < 180) setTimeout(enforceDarkOnly, 80);
    setTimeout(runFast, 80);
    setTimeout(runFast, 280);
    setTimeout(runFast, 650);
  }, true);
  // Ultra-lightweight (<0.05ms) modal check: ONLY runs enhanceModals/QR if a visible modal lacks enhancement
  setInterval(() => {
    if (!hasAnyModalOpen()) return;
    const needEnhance = Array.from(document.querySelectorAll(".ant-modal-content, .ant-drawer-content, [role='dialog']")).some((el) => {
      if (el.querySelector(".op-v59-mult-host, .op-v59-epqr-acc")) return false;
      const r = el.getBoundingClientRect();
      return r.width > 220 && r.height > 120;
    });
    if (needEnhance) runFast();
  }, 600);

  // ULTRA-LIGHT observer: direct children of <body> ONLY (subtree: false -> 0% idle CPU, zero hang risk!)
  if (document.body) {
    const portalObs = new MutationObserver(() => kick(45));
    portalObs.observe(document.body, { childList: true, subtree: false });
  }

  setTimeout(() => { loadState(true); enforceDarkOnly(); runFast(); }, 150);
})();
/* === OP_V59_PRO_SUITE_END === */
/* === OP_V67_CORE_STABILITY_START === */
(function () {
  if (window.__OP_V67_CORE_STABILITY__) return;
  window.__OP_V67_CORE_STABILITY__ = true;

  const STYLE_ID = "ov-v67-core-stability-style";
  if (!document.getElementById(STYLE_ID)) {
    const s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      /* Prevent Chromium/Edge GPU blackout flicker on modal masks */
      .ant-modal-mask,
      .ant-drawer-mask {
        background: rgba(5, 8, 16, 0.56) !important;
        backdrop-filter: none !important;
        -webkit-backdrop-filter: none !important;
      }
      .ant-modal-wrap,
      .ant-drawer-content-wrapper {
        background: transparent !important;
      }
      body.ant-scrolling-effect {
        width: 100% !important;
        padding-right: 0 !important;
      }
    `;
    document.head.appendChild(s);
  }

  function isModalVisible() {
    const els = document.querySelectorAll(".ant-modal-content, .ant-drawer-content, [role='dialog']");
    for (const el of els) {
      const r = el.getBoundingClientRect();
      if (r.width > 200 && r.height > 110) {
        const cs = getComputedStyle(el);
        if (cs.display !== "none" && cs.visibility !== "hidden" && cs.opacity !== "0") return true;
      }
    }
    return false;
  }

  function isOverlayVisible() {
    if (isModalVisible()) return true;
    const dd = document.querySelector(".ant-dropdown:not(.ant-dropdown-hidden), .ant-popover:not(.ant-popover-hidden), .ant-select-dropdown:not(.ant-select-dropdown-hidden)");
    if (dd) {
      const r = dd.getBoundingClientRect();
      if (r.width > 40 && r.height > 20) return true;
    }
    return false;
  }

  window.__opV67ModalOpen = isModalVisible;
  window.__opV67OverlayOpen = isOverlayVisible;
})();
/* === OP_V67_CORE_STABILITY_END === */
/* === OP_V72_MOBILE_ONLY_START === */
(function () {
  if (window.__OP_V72_MOBILE_ONLY__) return;
  window.__OP_V72_MOBILE_ONLY__ = true;

  const STYLE_ID = "ov-v72-mobile-only-style";
  const isMobile = () => window.innerWidth <= 768;

  function lockMobileViewport() {
    if (!isMobile()) return;
    let vp = document.querySelector('meta[name="viewport"]');
    if (!vp) {
      vp = document.createElement("meta");
      vp.name = "viewport";
      document.head.appendChild(vp);
    }
    const desired = "width=device-width, initial-scale=1.0, maximum-scale=1.0, viewport-fit=cover";
    if (vp.getAttribute("content") !== desired) vp.setAttribute("content", desired);
  }

  function injectV72Style() {
    let s = document.getElementById(STYLE_ID);
    if (s) {
      if (document.head.lastElementChild !== s) document.head.appendChild(s);
      return;
    }
    s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      /* Always hide broken Pearl Ivory (Light) card inside Theme Studio modal */
      .op-v72-hide-light-card { display: none !important; }

      /* =====================================================================
         STRICTLY MOBILE-ONLY RULES (<= 768px) — ZERO EFFECT ON WINDOWS DESKTOP!
         ===================================================================== */
      @media (max-width: 768px) {
        /* 1) Viewport lock & prevent accidental iOS pull-to-refresh on swipe */
        html, body {
          width: 100% !important;
          max-width: 100% !important;
          overflow-x: hidden !important;
          overscroll-behavior-y: none !important;
          margin: 0 !important;
          padding: 0 !important;
          -webkit-text-size-adjust: 100% !important;
        }
        #root,
        .ant-layout,
        .ant-layout-has-sider,
        .ant-layout-content,
        main {
          width: 100% !important;
          max-width: 100% !important;
          min-width: 0 !important;
          overflow-x: hidden !important;
          box-sizing: border-box !important;
        }

        /* 2) Mobile Topbar strictly inside phone viewport (zero right-edge clip) */
        html body.op-m22-has-panel #op-m22-topbar {
          position: fixed !important;
          top: 0 !important;
          left: 0 !important;
          right: 0 !important;
          width: 100% !important;
          max-width: 100% !important;
          min-width: 0 !important;
          padding: env(safe-area-inset-top) 10px 0 10px !important;
          box-sizing: border-box !important;
          display: flex !important;
          align-items: center !important;
          justify-content: space-between !important;
          gap: 6px !important;
          overflow: hidden !important;
        }
        html body.op-m22-has-panel #op-m22-topbar .op-m22-tb-brand {
          min-width: 0 !important;
          flex: 1 1 auto !important;
          overflow: hidden !important;
        }
        html body.op-m22-has-panel #op-m22-topbar .op-m22-tb-title {
          white-space: nowrap !important;
          overflow: hidden !important;
          text-overflow: ellipsis !important;
          font-size: 12.5px !important;
        }
        html body.op-m22-has-panel #op-m22-topbar .op-m22-tb-actions {
          flex-shrink: 0 !important;
          gap: 5px !important;
        }

        /* 3) Clean Mobile Drawer (ZERO React ul.ant-menu DOM mutation, ZERO huge gap, ZERO duplicate logo/buttons) */
        html body .ant-drawer.op-m22-drawer .ant-drawer-body {
          display: flex !important;
          flex-direction: column !important;
          gap: 6px !important;
          padding: 12px 10px max(24px, env(safe-area-inset-bottom)) !important;
          overflow-y: auto !important;
          overflow-x: hidden !important;
          overscroll-behavior: contain !important;
          -webkit-overflow-scrolling: touch !important;
          touch-action: pan-y !important;
        }
        /* Eliminate giant empty gap inside drawer menu */
        html body .ant-drawer.op-m22-drawer .drawer-menu.ant-menu,
        html body .ant-drawer.op-m22-drawer ul.ant-menu {
          flex: 0 0 auto !important;
          height: auto !important;
          min-height: 0 !important;
        }
        html body .ant-drawer.op-m22-drawer .drawer-footer,
        html body .ant-drawer.op-m22-drawer .op-v72-gone,
        html body .ant-drawer.op-m22-drawer .op-v72-hide-moon,
        html body .ant-drawer.op-m22-drawer .drawer-header .sidebar-theme-cycle,
        html body .ant-drawer.op-m22-drawer .drawer-header-actions .sidebar-theme-cycle {
          display: none !important;
        }
        /* Keep native duplicate buttons clickable off-screen (powers 6 tiles + topbar 🎨) */
        html body .ant-drawer.op-m22-drawer .drawer-utility,
        html body .ant-drawer.op-m22-drawer .sider-utility,
        html body .ant-drawer.op-m22-drawer .op-v72-sr-hidden,
        html body .ant-drawer.op-m22-drawer .op-m22-lang-bar ~ *:not(.op-v23-lang-drawer):not(.op-sider-resellers-nav) {
          position: fixed !important;
          left: -9999px !important;
          top: -9999px !important;
          width: 1px !important;
          height: 1px !important;
          max-height: 1px !important;
          min-height: 0 !important;
          opacity: 0 !important;
          overflow: hidden !important;
          pointer-events: none !important;
          margin: 0 !important;
          padding: 0 !important;
          border: 0 !important;
        }
        html body .ant-drawer.op-m22-drawer .op-m22-brand-card {
          margin: 0 !important;
          padding: 10px 12px !important;
          border-radius: 14px !important;
          display: flex !important;
          align-items: center !important;
          justify-content: space-between !important;
          gap: 10px !important;
          flex-shrink: 0 !important;
        }
        html body .ant-drawer.op-m22-drawer .op-m22-brand-left {
          display: inline-flex !important;
          align-items: center !important;
          gap: 10px !important;
          min-width: 0 !important;
        }
        html body .ant-drawer.op-m22-drawer .op-m22-brand-actions {
          display: inline-flex !important;
          align-items: center !important;
          gap: 6px !important;
          flex-shrink: 0 !important;
        }
        html body .ant-drawer.op-m22-drawer .op-m22-brand-actions .drawer-close {
          width: 30px !important;
          height: 30px !important;
          border-radius: 9px !important;
          display: inline-flex !important;
          align-items: center !important;
          justify-content: center !important;
          background: rgba(255, 255, 255, 0.08) !important;
          border: 1px solid rgba(255, 255, 255, 0.14) !important;
          color: #e2e8f0 !important;
        }
        /* Clean, consistent Resellers button inside Mobile Drawer ONLY (icon preserved!) */
        html body .ant-drawer.op-m22-drawer .op-sider-resellers-nav {
          display: flex !important;
          align-items: center !important;
          gap: 10px !important;
          width: calc(100% - 16px) !important;
          height: 40px !important;
          min-height: 40px !important;
          margin: 2px 8px 4px !important;
          padding: 0 14px !important;
          border-radius: 10px !important;
          background: rgba(255, 255, 255, 0.03) !important;
          border: 1px solid rgba(255, 255, 255, 0.07) !important;
          color: rgba(226, 232, 240, 0.90) !important;
          font-size: 13.5px !important;
          font-weight: 500 !important;
          box-sizing: border-box !important;
          flex-shrink: 0 !important;
        }
        html body .ant-drawer.op-m22-drawer .op-sider-resellers-nav svg {
          width: 16px !important;
          height: 16px !important;
          min-width: 16px !important;
          flex-shrink: 0 !important;
          stroke: currentColor !important;
        }
        html body .ant-drawer.op-m22-drawer .op-m22-tile-grid {
          margin: 6px 0 4px !important;
          padding: 0 2px !important;
          flex-shrink: 0 !important;
        }
        html body .ant-drawer.op-m22-drawer .op-m22-lang-bar {
          margin: 4px 2px 12px !important;
          flex-shrink: 0 !important;
        }
        body.op-v72-silent-drawer .ant-drawer,
        body.op-v72-silent-drawer .ant-drawer-mask,
        body.op-v72-silent-drawer .ant-drawer-content-wrapper {
          opacity: 0 !important;
          pointer-events: none !important;
          transition: none !important;
        }

        /* 4) Main Content & 3x-ui Card Proportions on Mobile */
        html body.op-m22-has-panel main,
        html body.op-m22-has-panel .ant-layout-content {
          padding: calc(56px + env(safe-area-inset-top)) 8px calc(38px + env(safe-area-inset-bottom)) !important;
          margin: 0 !important;
          overflow-y: auto !important;
          overflow-x: hidden !important;
          -webkit-overflow-scrolling: touch !important;
          touch-action: pan-y !important;
        }
        main > *,
        main .ant-card,
        main .ant-card-head,
        main .ant-card-body,
        main .ant-row,
        main .ant-col,
        main .ant-space,
        main .ant-space-item,
        main .ant-tabs,
        main .ant-tabs-content-holder,
        main .ant-spin-nested-loading,
        main .ant-spin-container {
          min-width: 0 !important;
          max-width: 100% !important;
          box-sizing: border-box !important;
        }
        main .ant-row { margin-left: 0 !important; margin-right: 0 !important; }
        main .ant-space { flex-wrap: wrap !important; gap: 6px !important; }
        main .ant-card { border-radius: 16px !important; margin-bottom: 10px !important; overflow: hidden !important; }
        main .ant-card-body { padding: 0.55rem 0.65rem !important; }
        main .ant-card-head { padding: 0 12px !important; min-height: 44px !important; }
        main .ant-input-affix-wrapper,
        main .ant-input-search,
        main .ant-select,
        main .ant-picker,
        main .ant-btn { max-width: 100% !important; box-sizing: border-box !important; }

        /* 5) Sanaei (3x-ui) Isolated Scrollable Tables — ZERO vertical R/E/M/A/R/K! */
        html body main .ant-table-wrapper,
        html body main .ant-table,
        html body main .ant-table-container {
          width: 100% !important;
          max-width: 100% !important;
          min-width: 0 !important;
          border-radius: 12px !important;
          overflow: hidden !important;
        }
        html body main .ant-table-content,
        html body main .ant-table-body {
          width: 100% !important;
          max-width: 100% !important;
          overflow-x: auto !important;
          overflow-y: hidden !important;
          -webkit-overflow-scrolling: touch !important;
          touch-action: pan-x pan-y !important;
          scrollbar-width: thin !important;
        }
        html body main .ant-table table,
        html body main .ant-table-wrapper table {
          width: max-content !important;
          min-width: 100% !important;
          max-width: none !important;
          table-layout: auto !important;
        }
        html body main .ant-table colgroup col,
        html body main .ant-table-wrapper colgroup col {
          width: auto !important;
          min-width: auto !important;
        }
        html body main .ant-table-thead > tr > th,
        html body main .ant-table-thead > tr > th .ant-table-column-title,
        html body main .ant-table-thead > tr > th .ant-table-column-sorters {
          white-space: nowrap !important;
          word-break: keep-all !important;
          overflow-wrap: normal !important;
        }
        html body main .ant-table-thead > tr > th {
          padding: 10px 12px !important;
          font-size: 11.5px !important;
          font-weight: 700 !important;
          line-height: 1.3 !important;
          vertical-align: middle !important;
        }
        html body main .ant-table-tbody > tr > td {
          padding: 9px 12px !important;
          font-size: 12px !important;
          line-height: 1.4 !important;
          white-space: nowrap !important;
          word-break: normal !important;
          overflow-wrap: normal !important;
          vertical-align: middle !important;
        }
        html body main .ant-table-placeholder > td { padding: 24px 12px !important; text-align: center !important; }
        html body main .ant-table-placeholder .ant-empty,
        html body main .ant-table-placeholder > td > div {
          position: sticky !important;
          left: 0 !important;
          width: calc(100vw - 44px) !important;
          max-width: calc(100vw - 44px) !important;
          margin: 0 auto !important;
        }

        /* Custom table containers inside Clients Overview cards (smooth horizontal swipe) */
        .op-v72-card-table-wrap {
          width: 100% !important;
          max-width: 100% !important;
          overflow-x: auto !important;
          -webkit-overflow-scrolling: touch !important;
          touch-action: pan-x pan-y !important;
        }
        .op-v72-card-table-wrap table {
          width: max-content !important;
          min-width: 100% !important;
        }
        .op-v72-card-table-wrap th,
        .op-v72-card-table-wrap td {
          white-space: nowrap !important;
        }

        /* 6) Clients Overview Single-Line Filter Strip & Action Bar (ZERO "اتمام حجم" 2-line wrap!) */
        .op-v72-filter-strip {
          display: flex !important;
          flex-wrap: nowrap !important;
          align-items: center !important;
          gap: 6px !important;
          width: 100% !important;
          max-width: 100% !important;
          overflow-x: auto !important;
          overflow-y: hidden !important;
          -webkit-overflow-scrolling: touch !important;
          touch-action: pan-x pan-y !important;
          scrollbar-width: none !important;
          padding: 6px 8px !important;
          box-sizing: border-box !important;
        }
        .op-v72-filter-strip::-webkit-scrollbar { display: none !important; }
        .op-v72-filter-strip > button,
        .op-v72-filter-strip > a,
        .op-v72-filter-strip > div[role="button"],
        .op-v72-filter-strip > span {
          display: inline-flex !important;
          flex-direction: row !important;
          flex-wrap: nowrap !important;
          align-items: center !important;
          justify-content: center !important;
          gap: 5px !important;
          flex: 0 0 auto !important;
          white-space: nowrap !important;
          height: 30px !important;
          min-height: 30px !important;
          padding: 0 11px !important;
          font-size: 11.5px !important;
          line-height: 1 !important;
        }
        .op-v72-filter-strip * {
          white-space: nowrap !important;
          word-break: keep-all !important;
        }
        .op-v72-filter-strip > * > span,
        .op-v72-filter-strip > * > i,
        .op-v72-filter-strip > * > div {
          display: inline-flex !important;
          align-items: center !important;
          flex-shrink: 0 !important;
          margin: 0 !important;
        }
        .op-v72-action-row {
          display: flex !important;
          flex-wrap: wrap !important;
          align-items: center !important;
          gap: 6px !important;
          width: 100% !important;
        }
        .op-v72-action-row > button,
        .op-v72-action-row > .ant-btn {
          flex: 1 1 auto !important;
          min-width: fit-content !important;
          height: 32px !important;
          padding: 0 10px !important;
          font-size: 11.5px !important;
          white-space: nowrap !important;
          display: inline-flex !important;
          align-items: center !important;
          justify-content: center !important;
          gap: 5px !important;
        }

        /* 7) VPN Sales Bot Mobile Tabs & Single-Line URL Box */
        .op-v72-bot-tabs {
          display: flex !important;
          flex-wrap: wrap !important;
          align-items: center !important;
          gap: 6px !important;
          width: 100% !important;
          max-width: 100% !important;
          padding: 6px !important;
          box-sizing: border-box !important;
        }
        .op-v72-bot-tabs > button,
        .op-v72-bot-tabs > a,
        .op-v72-bot-tabs > [role="tab"],
        .op-v72-bot-tabs > [role="button"] {
          flex: 1 1 auto !important;
          min-width: fit-content !important;
          height: 34px !important;
          padding: 0 10px !important;
          font-size: 11.8px !important;
          white-space: nowrap !important;
          display: inline-flex !important;
          align-items: center !important;
          justify-content: center !important;
          gap: 5px !important;
          border-radius: 10px !important;
        }
        .op-v72-url-line {
          display: block !important;
          width: 100% !important;
          max-width: 100% !important;
          white-space: nowrap !important;
          overflow-x: auto !important;
          -webkit-overflow-scrolling: touch !important;
          font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
          font-size: 12.2px !important;
          line-height: 1.5 !important;
          padding: 7px 10px !important;
          border-radius: 9px !important;
          background: rgba(5, 9, 18, 0.55) !important;
          border: 1px solid rgba(148, 163, 184, 0.16) !important;
          direction: ltr !important;
          text-align: left !important;
          box-sizing: border-box !important;
          margin: 6px 0 10px !important;
          scrollbar-width: none !important;
        }
        .op-v72-url-line::-webkit-scrollbar { display: none !important; }

        /* 8) Modals, Domains & Iframes Smooth Mobile Layout */
        main iframe,
        .ant-layout-content iframe {
          width: 100% !important;
          max-width: 100% !important;
          min-width: 0 !important;
          min-height: calc(100dvh - 86px) !important;
          border: 0 !important;
          display: block !important;
        }
        main .ant-tabs-nav {
          overflow-x: auto !important;
          -webkit-overflow-scrolling: touch !important;
          max-width: 100% !important;
        }
        main .ant-tabs-nav-list {
          flex-wrap: nowrap !important;
          min-width: max-content !important;
        }
        html body .ant-modal-wrap {
          overflow-y: auto !important;
          -webkit-overflow-scrolling: touch !important;
          touch-action: pan-y !important;
          overscroll-behavior: contain !important;
          padding: 8px 0 24px !important;
        }
        html body .ant-modal {
          width: calc(100% - 14px) !important;
          max-width: calc(100% - 14px) !important;
          margin: 0 auto !important;
          top: 6px !important;
          padding-bottom: 16px !important;
        }
        html body .ant-modal .ant-modal-content.op-v59-pro-modal {
          display: flex !important;
          flex-direction: column !important;
          max-height: calc(100dvh - 20px) !important;
          overflow: hidden !important;
          border-radius: 16px !important;
        }
        html body .op-v59-pro-modal .ant-modal-header,
        html body .op-v59-pro-modal .ant-modal-footer { flex: 0 0 auto !important; }
        html body .op-v59-pro-modal .ant-modal-body {
          flex: 1 1 auto !important;
          min-height: 0 !important;
          max-height: none !important;
          overflow-y: auto !important;
          overflow-x: hidden !important;
          -webkit-overflow-scrolling: touch !important;
          touch-action: pan-y !important;
          overscroll-behavior: contain !important;
          padding: 12px 12px 18px !important;
        }
        .uplot, .uplot .u-wrap, .uplot canvas { background: transparent !important; }
        .op-v72-dark-chart-box {
          background: rgba(9, 14, 26, 0.52) !important;
          border: 1px solid rgba(148, 163, 184, 0.14) !important;
          border-radius: 12px !important;
        }
      }
    `;
    document.head.appendChild(s);
  }

  /* =========================================================================
     MODULE 1: CLEAN MOBILE DRAWER (ONLY WHEN <= 768px — NEVER TOUCHES REACT ul.ant-menu!)
     ========================================================================= */
  const DUP_BTN_RE = /^(Over-?Tun|Domains?\s*&\s*(Brand|SSL)|Smart\s*Direct|Direct\s*Connect|Panel\s*Themes?|Theme\s*Studio|Telegram\s*Support|پشتیبانی\s*تلگرام|اتصال\s*مستقیم|دامنه|تم\s*پنل|English|فارسی|Русский|Türkçe|العربية|Deutsch|Français|Español|中文|Logout|Log\s*out|خروج)/i;

  function cleanMobileDrawer(drawerBody) {
    if (!isMobile() || !drawerBody || !document.contains(drawerBody)) return;

    const brandCards = Array.from(drawerBody.querySelectorAll(".op-m22-brand-card"));
    brandCards.forEach((bc, idx) => { if (idx > 0) bc.remove(); });
    const brandCard = brandCards[0] || null;

    const hdr = drawerBody.querySelector(".drawer-header");
    if (hdr) {
      hdr.querySelectorAll("button, [role='button']").forEach((btn) => {
        if (btn.classList.contains("op-v22-sup-btn") || btn.classList.contains("drawer-close")) return;
        const meta = ((btn.getAttribute("aria-label") || "") + " " + (btn.getAttribute("title") || "") + " " + (btn.className || "") + " " + (btn.textContent || "")).toLowerCase();
        const svgHtml = (btn.innerHTML || "").toLowerCase();
        const isMoonOrSun = /moon|sun|dark|light|theme-cycle|تم روشن|حالت روشن|تغییر تم/.test(meta) ||
          (svgHtml.includes("svg") && /m21 12\.79|12\.79a9|a9 9 0 1 1|circle cx="12" cy="12" r="4"|circle cx="12" cy="12" r="5"/.test(svgHtml));
        if (isMoonOrSun && !/palette|studio|support|heart|close/.test(meta)) btn.classList.add("op-v72-hide-moon");
      });

      if (brandCard && !brandCard.dataset.opV72Merged) {
        brandCard.dataset.opV72Merged = "1";
        if (!brandCard.querySelector(".op-m22-brand-left")) {
          const left = document.createElement("div");
          left.className = "op-m22-brand-left";
          while (brandCard.firstChild) left.appendChild(brandCard.firstChild);
          brandCard.appendChild(left);
        }
        let right = brandCard.querySelector(".op-m22-brand-actions");
        if (!right) {
          right = document.createElement("div");
          right.className = "op-m22-brand-actions";
          brandCard.appendChild(right);
        }
        const heart = hdr.querySelector(".op-v22-sup-btn");
        const closeBtn = hdr.querySelector(".drawer-close");
        if (heart) right.appendChild(heart);
        if (closeBtn && !right.querySelector(".op-v73-drawer-x")) {
          const px = document.createElement("button");
          px.type = "button";
          px.className = "drawer-close op-v73-drawer-x";
          px.setAttribute("aria-label", "Close");
          px.textContent = "✕";
          px.addEventListener("click", (ev) => { ev.preventDefault(); ev.stopPropagation(); try { closeBtn.click(); } catch (_) {} });
          right.appendChild(px);
        }
      }
      hdr.classList.add("op-v72-gone");
    }

    const ourGrid = drawerBody.querySelector(".op-m22-tile-grid");
    const ourLang = drawerBody.querySelector(".op-m22-lang-bar");
    const mainMenu = drawerBody.querySelector("ul.ant-menu");

    // Hide duplicate top brand blocks outside brandCard
    Array.from(drawerBody.children).forEach((ch) => {
      if (ch === brandCard || ch === ourGrid || ch === ourLang || ch === mainMenu || ch.contains(mainMenu)) return;
      const t = (ch.textContent || "").replace(/\s+/g, " ").trim();
      if (/OVER-?PANEL/i.test(t) && /VIP|XRAY|v\d+\.\d+/i.test(t) && t.length < 80) ch.classList.add("op-v72-gone");
    });

    // Tag & visually hide ONLY the 6 duplicate bottom utility items (NEVER touch Resellers or ul.ant-menu!)
    drawerBody.querySelectorAll("button, a, [role='button'], div").forEach((el) => {
      if (el === drawerBody || el === ourGrid || el === ourLang || el === brandCard || el === mainMenu) return;
      if (ourGrid && (ourGrid.contains(el) || el.contains(ourGrid))) return;
      if (ourLang && (ourLang.contains(el) || el.contains(ourLang))) return;
      if (brandCard && (brandCard.contains(el) || el.contains(brandCard))) return;
      if (mainMenu && (mainMenu.contains(el) || el.contains(mainMenu))) return;
      if (el.classList.contains("op-sider-resellers-nav") || el.querySelector(".op-sider-resellers-nav")) return;
      if (el.closest(".op-v23-lang-drawer, .op-sider-resellers-nav")) return;

      const txt = (el.textContent || "").replace(/\s+/g, " ").trim();
      if (!txt || txt.length > 52) return;
      if (DUP_BTN_RE.test(txt)) {
        el.classList.add("op-v72-sr-hidden");
        if (/Over-?Tun/i.test(txt)) el.dataset.opV72NativeNav = "overtun";
        else if (/Domains?\s*&\s*(Brand|SSL)|دامنه/i.test(txt)) el.dataset.opV72NativeNav = "domains";
        else if (/Smart\s*Direct|Direct\s*Connect|اتصال\s*مستقیم/i.test(txt)) el.dataset.opV72NativeNav = "direct";
        else if (/Panel\s*Themes?|Theme\s*Studio|تم\s*پنل/i.test(txt)) el.dataset.opV72NativeNav = "theme";
        else if (/Telegram\s*Support|پشتیبانی\s*تلگرام/i.test(txt)) el.dataset.opV72NativeNav = "telegram";
        else if (/^(Logout|Log\s*out|خروج)/i.test(txt)) el.dataset.opV72NativeNav = "logout";
      }
    });
  }

  /* =========================================================================
     MODULE 2: SMART MOBILE NAV RUNNER (TOPBAR 🎨 + ALL 6 MOBILE TILES)
     ========================================================================= */
  function findMobileNavTarget(kind) {
    const tagged = document.querySelector(`[data-op-v72-native-nav="${kind}"]`);
    if (tagged && document.contains(tagged)) return tagged;

    const specs = {
      overtun:  { sel: ".op-sider-overtun-btn, [data-op-nav='overtun']", re: /Over-?Tun/i },
      domains:  { sel: ".op-sider-domains-btn, [data-op-nav='domains']", re: /Domains?\s*&\s*(Brand|SSL)|دامنه‌ها|دامنه و SSL/i },
      direct:   { sel: ".op-sider-direct-btn, .op-sider-smart-direct-btn, [data-op-nav='direct']", re: /Smart\s*Direct|Direct\s*Connect|اتصال\s*مستقیم/i },
      theme:    { sel: ".op-sider-theme-btn, #theme-cycle, .sidebar-theme-cycle, [data-op-nav='theme']", re: /Panel\s*Themes?|Theme\s*Studio|تم\s*پنل|تم‌های پنل/i },
      telegram: { sel: ".op-tg-support-item, a[href*='t.me']", re: /Telegram\s*Support|پشتیبانی\s*تلگرام/i },
      logout:   { sel: ".drawer-utility .ant-menu-item", re: /^(Logout|Log\s*out|Sign\s*out|خروج)$/i }
    };
    const sp = specs[kind];
    if (!sp) return null;

    if (sp.sel) {
      const hit = document.querySelector(sp.sel);
      if (hit && !hit.closest(".op-m22-tile-grid, #op-m22-topbar")) return hit;
    }

    const candidates = Array.from(document.querySelectorAll(".ant-drawer-body button, .ant-drawer-body a, .ant-drawer-body [role='button']"));
    for (const el of candidates) {
      if (el.closest(".op-m22-tile-grid, #op-m22-topbar, .op-m22-lang-bar, .op-v23-lang-drawer")) continue;
      const t = (el.textContent || "").replace(/\s+/g, " ").trim();
      if (t && t.length <= 55 && sp.re.test(t)) return el;
    }
    return null;
  }

  function clickNavEl(el, kind) {
    if (!el) return false;
    if (kind === "telegram") {
      const href = el.getAttribute("href") || el.querySelector("a[href]")?.getAttribute("href");
      if (href) { window.open(href, "_blank", "noopener,noreferrer"); return true; }
    }
    try { el.click(); return true; } catch (_) { return false; }
  }

  function clickMobileNav(kind) {
    const directHit = findMobileNavTarget(kind);
    if (directHit) {
      clickNavEl(directHit, kind);
      if (kind === "theme") { setTimeout(scrubThemeStudio, 60); setTimeout(scrubThemeStudio, 240); }
      return;
    }
    const handle = document.querySelector("button.drawer-handle");
    if (!handle) return;
    document.body.classList.add("op-v72-silent-drawer");
    try { handle.click(); } catch (_) {}
    setTimeout(() => {
      const db = document.querySelector(".ant-drawer .ant-drawer-body");
      if (db) cleanMobileDrawer(db);
      const hit = findMobileNavTarget(kind);
      if (hit) clickNavEl(hit, kind);
      setTimeout(() => {
        const closeBtn = document.querySelector(".ant-drawer-open .drawer-close, .ant-drawer .drawer-close, .op-m22-brand-card .drawer-close");
        const mask = document.querySelector(".ant-drawer-open .ant-drawer-mask");
        if (closeBtn) { try { closeBtn.click(); } catch (_) {} }
        else if (mask) { try { mask.click(); } catch (_) {} }
        setTimeout(() => {
          document.body.classList.remove("op-v72-silent-drawer");
          if (kind === "theme") scrubThemeStudio();
        }, 120);
      }, 60);
    }, 150);
  }

  // Export aliases so existing mobile topbar/drawer hooks in v22 always connect cleanly
  window.__opV72ClickNav = clickMobileNav;
  window.__opV69ClickNav = clickMobileNav;
  window.__opV68ClickNav = clickMobileNav;
  window.__opV72CleanMobileDrawer = cleanMobileDrawer;
  window.__opV69CleanMobileDrawer = cleanMobileDrawer;
  window.__opV68CleanMobileDrawer = cleanMobileDrawer;

  /* =========================================================================
     MODULE 3: MOBILE BRIDGES FOR "+ کلاینت جدید" (ADD CLIENT) & PENCIL (EDIT INBOUND)
               STRICTLY ACTIVE ONLY WHEN isMobile() (<= 768px)!
     ========================================================================= */
  const MULTILANG_EDIT_RE = /^(Edit|Edit Inbound|Modify|ویرایش|ویرایش ورودی|Редактировать|Изменить|تعديل|Düzenle|编辑|修改|Bearbeiten|Modifier|Editar|Modifica|編集|편집|Chỉnh sửa)/i;
  const ADD_CLIENT_BTN_RE = /^(\+?\s*)?(کلاینت جدید|افزودن کلاینت|کاربر جدید|Add Client|New Client|Добавить клиента|إضافة عميل|Müşteri Ekle|添加用户|添加客户端)(\s*\+)?$/i;

  function isPencilSvg(el) {
    const svg = el.querySelector("svg");
    if (!svg) return false;
    const cls = (svg.getAttribute("class") || "") + " " + (el.className || "");
    if (/pencil|edit|pen/i.test(cls)) return true;
    return /21\.174|18\.5\s*2\.5|17\s*3a2|11\s*4H4|16\.862|M3\s*17\.25|M15\.232|M12\s*20h9/i.test(svg.innerHTML || "");
  }

  function findCustomCardAncestor(btn) {
    let host = btn.parentElement;
    for (let i = 0; i < 6 && host && host !== document.body; i++) {
      const txt = host.textContent || "";
      if (/(Port|پورت)\s*:\s*\d{2,5}/i.test(txt) && /\b(VLESS|VMess|Trojan|Shadowsocks|Hysteria|TUIC|WireGuard)\b/i.test(txt)) {
        return host;
      }
      host = host.parentElement;
    }
    return null;
  }

  function findNativeToolbarPlusBtn() {
    const main = document.querySelector("main, .ant-layout-content");
    if (!main) return null;
    const btns = Array.from(main.querySelectorAll("button"));
    return btns.find((b) => {
      if (b.closest(".ant-modal, .ant-drawer, #op-ar-widget")) return false;
      if (findCustomCardAncestor(b)) return false;
      const r = b.getBoundingClientRect();
      if (r.width < 24 || r.width > 120 || r.height < 24 || r.height > 60) return false;
      const t = (b.textContent || "").trim();
      const html = b.innerHTML || "";
      return t === "+" ||
        !!b.querySelector(".anticon-plus") ||
        (/svg/i.test(html) && /M12\s*5v14|M5\s*12h14|M482\s*152|M12\s*4\.5v15|line[^>]*x1="12"[^>]*y1="5"/i.test(html));
    }) || null;
  }

  function findNativeMobileMoreBtn(remark, portStr) {
    const main = document.querySelector("main, .ant-layout-content");
    if (!main) return null;
    const moreBtns = Array.from(main.querySelectorAll("button")).filter((b) => {
      if (b.closest(".ant-modal, .ant-drawer, #op-ar-widget")) return false;
      if (findCustomCardAncestor(b)) return false;
      const cls = (b.className || "") + " " + (b.getAttribute("aria-label") || "") + " " + (b.getAttribute("title") || "");
      const html = b.innerHTML || "";
      return /more|ellipsis|dropdown|menu/i.test(cls) ||
        !!b.querySelector(".anticon-more, .anticon-ellipsis") ||
        (html.includes("<circle") && (html.match(/<circle/g) || []).length >= 3) ||
        /⋮|⋯|\.\.\./.test((b.textContent || "").trim());
    });
    if (!moreBtns.length) return null;
    if (moreBtns.length === 1) return moreBtns[0];
    for (const mb of moreBtns) {
      let row = mb.parentElement;
      for (let i = 0; i < 5 && row && row !== main; i++) {
        const rt = row.textContent || "";
        if (remark && rt.includes(remark)) return mb;
        if (portStr && rt.includes(portStr)) return mb;
        row = row.parentElement;
      }
    }
    return moreBtns[0];
  }

  function clickDropdownEditItem() {
    const menus = Array.from(document.querySelectorAll(".ant-dropdown:not(.ant-dropdown-hidden), .ant-popover:not(.ant-popover-hidden), [role='menu']"));
    for (const m of menus) {
      const r = m.getBoundingClientRect();
      if (r.width < 40 || r.height < 20) continue;
      const items = Array.from(m.querySelectorAll("li, [role='menuitem'], button, a"));
      let hit = items.find((it) => it.querySelector(".anticon-edit") || isPencilSvg(it));
      if (!hit) hit = items.find((it) => MULTILANG_EDIT_RE.test((it.textContent || "").trim()));
      if (hit) { try { hit.click(); } catch (_) {} return true; }
    }
    return false;
  }

  document.addEventListener("click", (ev) => {
    return; /* v82: superseded by unified non-competing desktop+mobile bridge */
    const t = ev.target;
    if (!t || !t.closest) return;
    const btn = t.closest("button");
    if (!btn || btn.closest(".ant-modal, .ant-drawer, .ant-dropdown, #op-m22-topbar")) return;

    const cardHost = findCustomCardAncestor(btn);
    if (!cardHost) return;

    const btnTxt = (btn.textContent || "").replace(/\s+/g, " ").trim();

    // A) Mobile "+ کلاینت جدید" / "+ Add Client" inside Clients Overview card -> open native Add Client modal!
    if (ADD_CLIENT_BTN_RE.test(btnTxt)) {
      // Let native handler run first; only fallback to toolbar "+" if no modal opened after 220ms
      setTimeout(() => {
        if (window.__opV67ModalOpen && window.__opV67ModalOpen()) return;
        const nativePlus = findNativeToolbarPlusBtn();
        if (nativePlus) { try { nativePlus.click(); } catch (_) {} }
      }, 220);
      return;
    }

    // B) Mobile Edit Inbound Pencil inside custom Inbound card -> open native ⋮ -> Edit modal!
    const hasDesktopTableRows = Array.from(document.querySelectorAll("main .ant-table-tbody tr")).some((tr) => {
      const r = tr.getBoundingClientRect();
      return r.width > 300 && r.height > 20;
    });
    if (hasDesktopTableRows) return;

    const meta = ((btn.getAttribute("title") || "") + " " + (btn.getAttribute("aria-label") || "") + " " + (btn.className || "")).toLowerCase();
    if (!(/edit|pencil|ویرایش/.test(meta) || isPencilSvg(btn))) return;

    const cardTxt = cardHost.textContent || "";
    const pm = cardTxt.match(/(?:Port|پورت)\s*:\s*(\d{2,5})/i);
    const portStr = pm ? pm[1] : "";
    let remark = "";
    for (const el of cardHost.querySelectorAll("h1, h2, h3, h4, strong, b, span, div")) {
      const s = (el.textContent || "").trim();
      if (el.children.length === 0 && s.length >= 2 && s.length <= 48 &&
          !/^(VLESS|VMess|Trojan|Shadowsocks|Port|پورت|All:|Live:|0 B|\d+|Reality|TCP|WS|gRPC|TLS)/i.test(s)) {
        remark = s;
        break;
      }
    }
    const moreBtn = findNativeMobileMoreBtn(remark, portStr);
    if (!moreBtn) return;

    ev.preventDefault();
    ev.stopImmediatePropagation();
    try { moreBtn.click(); } catch (_) {}
    let tries = 0;
    const poll = () => {
      tries++;
      if (clickDropdownEditItem()) return;
      if (tries < 8) setTimeout(poll, 70);
    };
    setTimeout(poll, 55);
  }, true);

  /* =========================================================================
     MODULE 4: THEME STUDIO SCRUB + MOBILE PAGE POLISH (FILTER STRIP, BOT, IFRAMES)
     ========================================================================= */
  function scrubThemeStudio() {
    const scopes = document.querySelectorAll(".ant-modal-content, [role='dialog'], body > div:not(#root)");
    for (const sc of scopes) {
      if (!sc || sc.offsetHeight < 120 || sc.offsetWidth < 200) continue;
      const txt = (sc.textContent || "");
      if (!/Theme\s*Studio|Pearl\s*Ivory|Obsidian|استودیو تم/i.test(txt)) continue;
      const nodes = Array.from(sc.querySelectorAll("button, [role='button'], div, li"));
      for (const el of nodes) {
        if (el.classList.contains("op-v72-hide-light-card")) continue;
        const et = (el.textContent || "").trim();
        if (!et || et.length > 90) continue;
        if (/Pearl\s*Ivory|\(Light\)|تم\s*روشن|تم\s*سفید/i.test(et) && !/Theme\s*Studio|Obsidian|Midnight|Emerald|Crimson|Amethyst/i.test(et)) {
          let card = el;
          while (card.parentElement && card.parentElement !== sc) {
            const pt = (card.parentElement.textContent || "").trim();
            if (/Obsidian|Midnight|Emerald|Crimson|Amethyst|Royal|Theme\s*Studio/i.test(pt)) break;
            card = card.parentElement;
          }
          card.classList.add("op-v72-hide-light-card");
        }
      }
    }
  }

  const IFRAME_MOBILE_CSS = `
    @media (max-width: 768px) {
      html, body { width: 100% !important; max-width: 100% !important; overflow-x: hidden !important; margin: 0 !important; padding: 6px !important; box-sizing: border-box !important; }
      *, *::before, *::after { box-sizing: border-box !important; }
      body > *, main, section, header, nav, .container, .wrap, .card, .panel, .grid, .row { max-width: 100% !important; min-width: 0 !important; }
      [style*="grid-template-columns"], .grid, .cards, .stats-grid { grid-template-columns: 1fr !important; }
      header, .header, .topbar, .toolbar, .tabs, .actions, .btn-group { flex-wrap: wrap !important; gap: 6px !important; }
      input, select, textarea, button { max-width: 100% !important; }
    }
  `;

  function enhanceMobilePages() {
    if (!isMobile()) return;
    const main = document.querySelector("main, .ant-layout-content");
    if (!main) return;

    // 1) Tag Clients Overview filter pills & VPN Sales Bot tabs structurally (works in ALL languages!)
    const btns = Array.from(main.querySelectorAll("button, [role='button'], [role='tab']"));
    const parentMap = new Map();
    btns.forEach((b) => {
      const p = b.parentElement;
      if (!p || p.closest("table, .ant-modal, .ant-drawer, .ant-menu")) return;
      if (!parentMap.has(p)) parentMap.set(p, []);
      parentMap.get(p).push(b);
    });
    parentMap.forEach((list, parent) => {
      if (list.length >= 4 && list.length <= 8) {
        if (list.filter((b) => /\d+/.test((b.textContent || "").trim())).length >= 3) {
          parent.classList.add("op-v72-filter-strip");
          const next = parent.nextElementSibling;
          if (next && next.querySelectorAll("button").length >= 2) next.classList.add("op-v72-action-row");
        }
      }
      if (list.length >= 2 && list.length <= 4) {
        if (/Overview\s*&\s*Setup|Connect\s*Local|Bot\s*C|نمای\s*کلی|اتصال\s*محلی|کنترل\s*ربات/i.test(parent.textContent || "")) {
          parent.classList.add("op-v72-bot-tabs");
        }
      }
    });

    // 2) Ensure custom tables inside Clients Overview cards scroll horizontally smoothly
    main.querySelectorAll("table").forEach((tbl) => {
      if (!tbl.closest(".ant-table") && tbl.parentElement) tbl.parentElement.classList.add("op-v72-card-table-wrap");
    });

    // 3) Bot Web Panel URL clean single-line box
    if (/VPN\s*Sales\s*Bot|ربات\s*فروش|overal-bot/i.test((main.textContent || "").slice(0, 600))) {
      main.querySelectorAll("div, p, span, a, code").forEach((el) => {
        if (el.children.length > 0 || el.classList.contains("op-v72-url-line")) return;
        if (/^https?:\/\/[^\s]{12,180}$/i.test((el.textContent || "").trim())) el.classList.add("op-v72-url-line");
      });
    }

    // 4) Fix white System History chart canvas box on mobile
    main.querySelectorAll("canvas").forEach((cv) => {
      let cur = cv.parentElement;
      for (let i = 0; i < 4 && cur && cur !== main; i++) {
        const bg = getComputedStyle(cur).backgroundColor || "";
        const m = bg.match(/rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([\d.]+))?\)/);
        if (m && (m[4] === undefined || parseFloat(m[4]) > 0.3) && (0.299 * (+m[1]) + 0.587 * (+m[2]) + 0.114 * (+m[3])) > 170) {
          cur.classList.add("op-v72-dark-chart-box");
        }
        cur = cur.parentElement;
      }
    });

    // 5) Inject responsive CSS into same-origin iframes (Smart Direct / Over-Tun)
    document.querySelectorAll("iframe").forEach((fr) => {
      try {
        const doc = fr.contentDocument;
        if (doc && doc.head && !doc.getElementById("ov-v72-iframe-mobile-css")) {
          const st = doc.createElement("style");
          st.id = "ov-v72-iframe-mobile-css";
          st.textContent = IFRAME_MOBILE_CSS;
          doc.head.appendChild(st);
        }
      } catch (_) {}
    });
  }

  function runV72() { try {
    injectV72Style();
    scrubThemeStudio();
    if (!isMobile()) return; // ZERO work on desktop!
    lockMobileViewport();
    const db = document.querySelector(".ant-drawer .ant-drawer-body");
    if (db) cleanMobileDrawer(db);
    enhanceMobilePages();
  } catch (e) { console.error('[OP-V72]', e); } }

  let t72 = null;
  function kickV72(ms) {
    if (t72) clearTimeout(t72);
    t72 = setTimeout(() => { t72 = null; runV72(); }, ms || 60);
  }

  if (document.body) {
    const portalObs = new MutationObserver(() => {
      kickV72(35);
      setTimeout(runV72, 200);
    });
    portalObs.observe(document.body, { childList: true, subtree: false });
  }

  const pPush = history.pushState;
  history.pushState = function () { const r = pPush.apply(this, arguments); kickV72(120); setTimeout(runV72, 420); return r; };
  window.addEventListener("popstate", () => { kickV72(120); setTimeout(runV72, 420); });
  window.addEventListener("load", () => { runV72(); setTimeout(runV72, 450); });
  document.addEventListener("click", () => {
    setTimeout(runV72, 70);
    setTimeout(runV72, 260);
  }, true);

  runV72();
  setTimeout(runV72, 300);
})();
/* === OP_V72_MOBILE_ONLY_END === */
/* === OP_V76_API_SCHEMAS_CSS_START === */
(function () {
  if (window.__OP_V76_API_SCHEMAS_CSS__) return;
  window.__OP_V76_API_SCHEMAS_CSS__ = true;
  const ID = "ov-v76-api-schemas-style";
  if (document.getElementById(ID)) return;
  const s = document.createElement("style");
  s.id = ID;
  s.textContent = `
    /* Clean VIP styling for Swagger Schemas / Models (removes ugly white focus box & cramped text) */
    .api-docs-page .swagger-ui section.models {
      border: 1px solid rgba(148, 163, 184, 0.2) !important;
      border-radius: 16px !important;
      background: rgba(11, 17, 30, 0.88) !important;
      overflow: hidden !important;
    }
    .api-docs-page .swagger-ui section.models .model-container {
      margin: 8px 14px !important;
      padding: 10px 14px !important;
      border-radius: 12px !important;
      background: rgba(15, 23, 42, 0.65) !important;
      border: 1px solid rgba(148, 163, 184, 0.14) !important;
    }
    .api-docs-page .swagger-ui section.models .model-container:hover {
      background: rgba(15, 23, 42, 0.85) !important;
      border-color: rgba(56, 189, 248, 0.28) !important;
    }
    .api-docs-page .swagger-ui .model-box {
      display: block !important;
      width: 100% !important;
      padding: 6px 4px !important;
      background: transparent !important;
      box-sizing: border-box !important;
    }
    /* Kill the thick white focus rectangle around expand arrows */
    .api-docs-page .swagger-ui .model-box-control,
    .api-docs-page .swagger-ui .models-control,
    .api-docs-page .swagger-ui .opblock-summary-control {
      outline: none !important;
      box-shadow: none !important;
      border: none !important;
      background: transparent !important;
      cursor: pointer !important;
    }
    .api-docs-page .swagger-ui .model-box-control:focus,
    .api-docs-page .swagger-ui .model-box-control:focus-visible {
      outline: none !important;
      box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.35) !important;
      border-radius: 6px !important;
    }
    .api-docs-page .swagger-ui .model-toggle::after {
      filter: invert(82%) sepia(15%) saturate(600%) hue-rotate(175deg) brightness(105%) !important;
      opacity: 0.9 !important;
    }
    .api-docs-page .swagger-ui table.model {
      width: 100% !important;
      max-width: 780px !important;
      border-collapse: collapse !important;
      margin-top: 6px !important;
    }
    .api-docs-page .swagger-ui table.model tr {
      border-bottom: 1px solid rgba(148, 163, 184, 0.09) !important;
    }
    .api-docs-page .swagger-ui table.model tr:last-child {
      border-bottom: none !important;
    }
    .api-docs-page .swagger-ui table.model tr.property-row > td {
      padding: 7px 10px 7px 4px !important;
      vertical-align: top !important;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
      font-size: 13px !important;
      line-height: 1.65 !important;
      color: #e2e8f0 !important;
    }
    .api-docs-page .swagger-ui table.model tr.property-row > td:first-child {
      width: 280px !important;
      min-width: 200px !important;
      color: #f1f5f9 !important;
      font-weight: 600 !important;
    }
    .api-docs-page .swagger-ui .model .star {
      color: #fb7185 !important;
      margin-left: 2px !important;
    }
    /* Style {...} collapsed buttons as clean interactive pills */
    .api-docs-page .swagger-ui .model-hint {
      display: inline-block !important;
      padding: 1px 8px !important;
      border-radius: 6px !important;
      background: rgba(56, 189, 248, 0.1) !important;
      border: 1px solid rgba(56, 189, 248, 0.28) !important;
      color: #7dd3fc !important;
      font-size: 11.5px !important;
      font-weight: 700 !important;
    }
    .api-docs-page .swagger-ui .model-box-control:hover .model-hint {
      background: rgba(56, 189, 248, 0.22) !important;
      border-color: rgba(56, 189, 248, 0.55) !important;
    }
    .api-docs-page .swagger-ui .prop-type {
      color: #38bdf8 !important;
      font-weight: 700 !important;
    }
    .api-docs-page .swagger-ui .prop-format {
      color: #f7d273 !important;
      font-size: 12px !important;
    }
    .api-docs-page .swagger-ui .model .property.primitive {
      color: #94a3b8 !important;
      font-size: 12px !important;
      line-height: 1.6 !important;
    }
    .api-docs-page .swagger-ui .brace-open,
    .api-docs-page .swagger-ui .brace-close {
      color: #64748b !important;
      font-weight: 700 !important;
    }
  `;
  document.head.appendChild(s);
})();
/* === OP_V76_API_SCHEMAS_CSS_END === */
/* === OP_V77_API_EXPLORER_START === */
(function () {
  if (window.__OP_V77_API_EXPLORER__) return;
  window.__OP_V77_API_EXPLORER__ = true;

  const STYLE_ID = "ov-v77-api-explorer-style";
  const TOKEN_KEY = "op_v75_api_studio_token";

  let specData = null;
  let allOps = [];
  let allTags = [];
  let activeTag = "";
  let activeMethod = "ALL";
  let searchQuery = "";
  let activeLang = "curl";
  let activeSdkOp = {
    method: "GET",
    path: "/panel/api/server/status",
    summary: "Server Status",
    bodySample: null
  };

  function isApiDocsRoute() {
    return /\/api-docs(\/|$)/i.test(window.location.pathname || "") || !!document.querySelector(".api-docs-page, .swagger-ui");
  }

  function getBasePath() {
    if (window.OP_BASE_PATH && typeof window.OP_BASE_PATH === "string") {
      return "/" + window.OP_BASE_PATH.replace(/^\/+|\/+$/g, "") + "/";
    }
    const p = window.location.pathname || "/";
    const idx = p.indexOf("/panel/");
    if (idx > 0) return p.slice(0, idx + 1);
    return "/";
  }

  function getStoredToken() {
    try { return (sessionStorage.getItem(TOKEN_KEY) || "").trim(); } catch (_) { return ""; }
  }
  function setStoredToken(v) {
    try {
      const clean = (v || "").trim().replace(/^Bearer\s+/i, "");
      if (clean) sessionStorage.setItem(TOKEN_KEY, clean);
      else sessionStorage.removeItem(TOKEN_KEY);
    } catch (_) {}
  }

  function escHtml(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function copyTxt(str, btn, okLabel) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(str).catch(() => {});
    } else {
      try {
        const ta = document.createElement("textarea");
        ta.value = str; ta.style.cssText = "position:fixed;opacity:0";
        document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
      } catch (_) {}
    }
    if (btn) {
      const old = btn.textContent;
      btn.textContent = okLabel || "Copied ✓";
      setTimeout(() => { if (btn) btn.textContent = old; }, 1300);
    }
  }

  // Resolve OpenAPI $ref schema into a clean sample JSON value (recursion-safe)
  function sampleFromSchema(schema, depth) {
    if (!schema || depth > 3) return {};
    if (schema.$ref && specData && specData.components && specData.components.schemas) {
      const name = String(schema.$ref).split("/").pop();
      const target = specData.components.schemas[name];
      if (target) return sampleFromSchema(target, depth + 1);
    }
    if (schema.example !== undefined) return schema.example;
    if (schema.default !== undefined) return schema.default;
    if (Array.isArray(schema.enum) && schema.enum.length) return schema.enum[0];
    if (schema.allOf && Array.isArray(schema.allOf)) {
      const merged = {};
      schema.allOf.forEach((sub) => {
        const v = sampleFromSchema(sub, depth + 1);
        if (v && typeof v === "object" && !Array.isArray(v)) Object.assign(merged, v);
      });
      return merged;
    }
    const t = schema.type || (schema.properties ? "object" : (schema.items ? "array" : "string"));
    if (t === "object") {
      const out = {};
      const props = schema.properties || {};
      const keys = Object.keys(props).slice(0, 14);
      keys.forEach((k) => { out[k] = sampleFromSchema(props[k], depth + 1); });
      return out;
    }
    if (t === "array") return [sampleFromSchema(schema.items || { type: "string" }, depth + 1)];
    if (t === "integer" || t === "number") return 0;
    if (t === "boolean") return true;
    return "";
  }

  function extractRequestBodySample(opObj) {
    try {
      const content = opObj && opObj.requestBody && opObj.requestBody.content;
      if (!content) return null;
      const jsonMedia = content["application/json"] || content["*/*"] || Object.values(content)[0];
      if (!jsonMedia) return null;
      if (jsonMedia.example !== undefined) return jsonMedia.example;
      if (jsonMedia.schema) return sampleFromSchema(jsonMedia.schema, 0);
    } catch (_) {}
    return null;
  }

  function buildFullUrl(pathTemplate, paramValues, queryValues) {
    const base = (window.location.origin + getBasePath()).replace(/\/$/, "");
    let p = String(pathTemplate || "");
    if (!p.startsWith("/")) p = "/" + p;
    Object.keys(paramValues || {}).forEach((k) => {
      const val = encodeURIComponent(String(paramValues[k] || ("{" + k + "}")));
      p = p.replace(new RegExp("\\{" + k + "\\}", "g"), val).replace(new RegExp(":" + k + "\\b", "g"), val);
    });
    const qs = Object.keys(queryValues || {})
      .filter((k) => queryValues[k] !== "" && queryValues[k] != null)
      .map((k) => encodeURIComponent(k) + "=" + encodeURIComponent(queryValues[k]))
      .join("&");
    return base + p + (qs ? "?" + qs : "");
  }

  function buildSnippet(lang, op, baseUrl, token) {
    const cleanBase = baseUrl.replace(/\/$/, "");
    const cleanPath = (op.path || "").startsWith("/") ? op.path : ("/" + (op.path || ""));
    const url = op.resolvedUrl || (cleanBase + cleanPath);
    const tok = token || "YOUR_API_TOKEN";
    const method = (op.method || "GET").toUpperCase();
    const bodyObj = op.bodySample;
    const hasBody = method !== "GET" && method !== "DELETE" && bodyObj !== null && bodyObj !== undefined;
    const bodyJson = hasBody ? (typeof bodyObj === "string" ? bodyObj : JSON.stringify(bodyObj, null, 2)) : "";
    const bodyCompact = hasBody ? (typeof bodyObj === "string" ? bodyObj : JSON.stringify(bodyObj)) : "";

    if (lang === "curl") {
      return `curl -X ${method} "${url}" \\\n  -H "Authorization: Bearer ${tok}" \\\n  -H "Accept: application/json"` +
        (hasBody ? ` \\\n  -H "Content-Type: application/json" \\\n  -d '${bodyCompact}'` : "");
    }
    if (lang === "python") {
      return `import requests\n\nurl = "${url}"\nheaders = {\n    "Authorization": "Bearer ${tok}",\n    "Accept": "application/json",\n}\n` +
        (hasBody
          ? `payload = ${bodyJson.replace(/\btrue\b/g, "True").replace(/\bfalse\b/g, "False").replace(/\bnull\b/g, "None")}\nresp = requests.${method.toLowerCase()}(url, headers=headers, json=payload, timeout=15)\n`
          : `resp = requests.${method.toLowerCase()}(url, headers=headers, timeout=15)\n`) +
        `print(resp.status_code, resp.json())`;
    }
    if (lang === "node") {
      return `const res = await fetch("${url}", {\n  method: "${method}",\n  headers: {\n    "Authorization": "Bearer ${tok}",\n    "Content-Type": "application/json"\n  }` +
        (hasBody ? `,\n  body: JSON.stringify(${bodyCompact})` : "") +
        `\n});\nconsole.log(res.status, await res.json());`;
    }
    if (lang === "php") {
      return `<?php\n$ch = curl_init("${url}");\ncurl_setopt_array($ch, [\n  CURLOPT_RETURNTRANSFER => true,\n  CURLOPT_CUSTOMREQUEST => "${method}",\n  CURLOPT_HTTPHEADER => [\n    "Authorization: Bearer ${tok}",\n    "Content-Type: application/json"\n  ],` +
        (hasBody ? `\n  CURLOPT_POSTFIELDS => '${bodyCompact}',` : "") +
        `\n]);\n$response = curl_exec($ch);\ncurl_close($ch);\necho $response;`;
    }
    return `req, _ := http.NewRequest("${method}", "${url}", ${hasBody ? 'bytes.NewBufferString(`' + bodyCompact + '`)' : "nil"})\nreq.Header.Set("Authorization", "Bearer ${tok}")\nreq.Header.Set("Content-Type", "application/json")\nresp, err := http.DefaultClient.Do(req)`;
  }

  // Proxy-safe fetch hook ONLY on /api-docs (keeps Bearer token & Nginx port/origin synced)
  if (!window.__OP_V77_FETCH_HOOKED__ && typeof window.fetch === "function") {
    window.__OP_V77_FETCH_HOOKED__ = true;
    const origFetch = window.fetch.bind(window);
    window.fetch = function (input, init) {
      try {
        if (isApiDocsRoute()) {
          const base = getBasePath();
          let urlStr = typeof input === "string" ? input : (input && input.url ? input.url : "");
          if (urlStr && (/\/panel\/api\//i.test(urlStr) || /\/api\/v\d+\//i.test(urlStr) || /openapi\.json/i.test(urlStr))) {
            let fixedUrl = urlStr;
            try {
              const u = new URL(urlStr, window.location.origin);
              if (u.origin !== window.location.origin && (u.hostname === "127.0.0.1" || u.hostname === "localhost" || u.port === "2053")) {
                u.protocol = window.location.protocol;
                u.host = window.location.host;
              }
              if (base !== "/" && u.pathname.startsWith("/panel/api/") && !u.pathname.startsWith(base)) {
                u.pathname = base.replace(/\/$/, "") + u.pathname;
              }
              fixedUrl = u.toString();
            } catch (_) {}
            const nextInit = Object.assign({}, init || {});
            const hdrs = new Headers(nextInit.headers || (typeof input !== "string" && input && input.headers ? input.headers : undefined));
            const tok = getStoredToken();
            if (tok && !hdrs.has("Authorization")) hdrs.set("Authorization", "Bearer " + tok);
            nextInit.headers = hdrs;
            if (!nextInit.credentials) nextInit.credentials = "include";
            return origFetch(typeof input === "string" ? fixedUrl : new Request(fixedUrl, input), nextInit);
          }
        }
      } catch (_) {}
      return origFetch(input, init);
    };
  }

  function injectStyle() {
    let s = document.getElementById(STYLE_ID);
    if (s) {
      if (document.head.lastElementChild !== s) document.head.appendChild(s);
      return;
    }
    s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      .api-docs-page,
      .api-docs-page .content-shell,
      .api-docs-page .content-area {
        background: transparent !important;
        color: #e2e8f0 !important;
        max-width: 100% !important;
        box-sizing: border-box !important;
      }

      /* Top Studio Command Deck */
      #op-v77-api-studio {
        width: 100% !important;
        max-width: 1380px !important;
        margin: 0 auto 16px !important;
        padding: 16px 18px !important;
        border-radius: 18px !important;
        background: radial-gradient(circle at 8% 0%, rgba(56, 189, 248, 0.14), transparent 46%),
                    radial-gradient(circle at 92% 0%, rgba(245, 196, 81, 0.12), transparent 44%),
                    linear-gradient(180deg, rgba(16, 23, 38, 0.96) 0%, rgba(10, 15, 27, 0.98) 100%) !important;
        border: 1px solid rgba(245, 196, 81, 0.26) !important;
        box-shadow: 0 14px 36px rgba(0, 0, 0, 0.36) !important;
        box-sizing: border-box !important;
        color: #e2e8f0 !important;
        display: flex !important;
        flex-direction: column !important;
        gap: 12px !important;
      }
      .op-api-top-row { display: flex !important; flex-wrap: wrap !important; align-items: center !important; justify-content: space-between !important; gap: 12px !important; }
      .op-api-brand { display: flex !important; align-items: center !important; gap: 12px !important; min-width: 0 !important; }
      .op-api-badge-ico {
        width: 40px !important; height: 40px !important; border-radius: 12px !important;
        background: linear-gradient(135deg, rgba(245, 196, 81, 0.22), rgba(56, 189, 248, 0.22)) !important;
        border: 1px solid rgba(245, 196, 81, 0.38) !important;
        display: inline-flex !important; align-items: center !important; justify-content: center !important;
        color: #f7d273 !important; flex-shrink: 0 !important;
      }
      .op-api-title { font-size: 16.5px !important; font-weight: 800 !important; color: #f8fafc !important; display: flex !important; align-items: center !important; gap: 8px !important; flex-wrap: wrap !important; }
      .op-api-pro-pill {
        direction: ltr !important; unicode-bidi: isolate !important;
        font-size: 10.5px !important; font-weight: 800 !important; padding: 2px 9px !important;
        border-radius: 999px !important; letter-spacing: 0.5px !important;
        background: rgba(245, 196, 81, 0.16) !important; border: 1px solid rgba(245, 196, 81, 0.42) !important; color: #f7d273 !important;
      }
      .op-api-pro-pill.cyan { background: rgba(56, 189, 248, 0.14) !important; border-color: rgba(56, 189, 248, 0.4) !important; color: #7dd3fc !important; }
      .op-api-sub { font-size: 12px !important; color: #94a3b8 !important; margin-top: 2px !important; }
      .op-api-top-actions { display: flex !important; flex-wrap: wrap !important; align-items: center !important; gap: 7px !important; }
      .op-api-url-pill {
        display: inline-flex !important; align-items: center !important; padding: 6px 11px !important;
        border-radius: 10px !important; background: rgba(5, 9, 18, 0.72) !important;
        border: 1px solid rgba(148, 163, 184, 0.22) !important;
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
        font-size: 12px !important; color: #7dd3fc !important; direction: ltr !important;
        max-width: 100% !important; overflow-x: auto !important; white-space: nowrap !important;
      }
      .op-api-btn {
        display: inline-flex !important; align-items: center !important; justify-content: center !important; gap: 6px !important;
        height: 33px !important; padding: 0 12px !important; border-radius: 10px !important;
        font-size: 12px !important; font-weight: 700 !important; cursor: pointer !important;
        border: 1px solid rgba(148, 163, 184, 0.24) !important;
        background: rgba(30, 41, 59, 0.78) !important; color: #f1f5f9 !important;
        transition: all 0.15s ease !important; white-space: nowrap !important;
      }
      .op-api-btn:hover { border-color: rgba(56, 189, 248, 0.58) !important; background: rgba(56, 189, 248, 0.18) !important; }
      .op-api-btn.gold { background: linear-gradient(135deg, rgba(245, 196, 81, 0.22), rgba(217, 119, 6, 0.22)) !important; border-color: rgba(245, 196, 81, 0.48) !important; color: #fde68a !important; }
      .op-api-btn.emerald { background: rgba(16, 185, 129, 0.16) !important; border-color: rgba(16, 185, 129, 0.44) !important; color: #6ee7b7 !important; }
      .op-api-btn.active { background: rgba(56, 189, 248, 0.24) !important; border-color: rgba(56, 189, 248, 0.65) !important; color: #e0f2fe !important; }

      .op-api-grid-2 { display: grid !important; grid-template-columns: minmax(0, 1.05fr) minmax(0, 1.15fr) !important; gap: 10px !important; }
      .op-api-box {
        background: rgba(7, 11, 22, 0.62) !important; border: 1px solid rgba(148, 163, 184, 0.16) !important;
        border-radius: 12px !important; padding: 9px 11px !important;
        display: flex !important; flex-wrap: wrap !important; align-items: center !important; gap: 7px !important; min-width: 0 !important;
      }
      .op-api-inp {
        flex: 1 1 170px !important; min-width: 0 !important; height: 33px !important; padding: 0 11px !important;
        border-radius: 9px !important; background: rgba(15, 23, 42, 0.92) !important;
        border: 1px solid rgba(148, 163, 184, 0.24) !important; color: #f8fafc !important;
        font-size: 12.2px !important; outline: none !important; box-sizing: border-box !important;
      }
      .op-api-inp:focus { border-color: rgba(56, 189, 248, 0.68) !important; }
      .op-api-method-pills { display: flex !important; flex-wrap: wrap !important; align-items: center !important; gap: 5px !important; direction: ltr !important; }
      .op-api-mpill {
        height: 28px !important; padding: 0 9px !important; border-radius: 8px !important;
        font-size: 11px !important; font-weight: 800 !important;
        border: 1px solid rgba(148, 163, 184, 0.22) !important;
        background: rgba(15, 23, 42, 0.72) !important; color: #cbd5e1 !important; cursor: pointer !important;
      }
      .op-api-mpill.active { background: rgba(56, 189, 248, 0.24) !important; border-color: rgba(56, 189, 248, 0.65) !important; color: #e0f2fe !important; }

      /* Collapsible SDK Builder */
      .op-api-sdk-wrap {
        background: rgba(5, 9, 18, 0.85) !important; border: 1px solid rgba(56, 189, 248, 0.26) !important;
        border-radius: 13px !important; overflow: hidden !important;
      }
      .op-api-sdk-wrap.is-collapsed { display: none !important; }
      .op-api-sdk-bar {
        display: flex !important; flex-wrap: wrap !important; align-items: center !important; justify-content: space-between !important;
        gap: 8px !important; padding: 9px 12px !important;
        background: rgba(15, 23, 42, 0.78) !important; border-bottom: 1px solid rgba(148, 163, 184, 0.14) !important;
      }
      .op-api-sdk-tabs { display: flex !important; flex-wrap: wrap !important; gap: 5px !important; direction: ltr !important; }
      .op-api-sdk-title {
        font-family: ui-monospace, Consolas, monospace !important; font-size: 12px !important; color: #f7d273 !important;
        direction: ltr !important; word-break: break-all !important;
      }
      .op-api-sdk-pre {
        margin: 0 !important; padding: 12px 14px !important; direction: ltr !important; text-align: left !important;
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
        font-size: 12.2px !important; line-height: 1.55 !important; color: #bae6fd !important;
        overflow-x: auto !important; white-space: pre !important; max-height: 260px !important;
      }

      /* =====================================================================
         OVER-PANEL INTERACTIVE API EXPLORER (ALL 221 ENDPOINTS & LIVE TESTER!)
         ===================================================================== */
      #op-v77-explorer {
        width: 100% !important;
        max-width: 1380px !important;
        margin: 12px auto 18px !important;
        padding: 14px !important;
        border-radius: 16px !important;
        background: rgba(11, 17, 30, 0.90) !important;
        border: 1px solid rgba(56, 189, 248, 0.22) !important;
        box-sizing: border-box !important;
        direction: ltr !important;
        text-align: left !important;
      }
      #op-v77-explorer.is-hidden { display: none !important; }
      .op-exp-tags {
        display: flex !important; flex-wrap: wrap !important; align-items: center !important; gap: 6px !important;
        padding-bottom: 12px !important; margin-bottom: 12px !important;
        border-bottom: 1px solid rgba(148, 163, 184, 0.15) !important;
      }
      .op-exp-tag-btn {
        display: inline-flex !important; align-items: center !important; gap: 6px !important;
        height: 31px !important; padding: 0 11px !important; border-radius: 9px !important;
        background: rgba(15, 23, 42, 0.78) !important; border: 1px solid rgba(148, 163, 184, 0.18) !important;
        color: #cbd5e1 !important; font-size: 12px !important; font-weight: 600 !important; cursor: pointer !important;
        transition: all 0.14s ease !important;
      }
      .op-exp-tag-btn:hover { border-color: rgba(56, 189, 248, 0.5) !important; color: #fff !important; }
      .op-exp-tag-btn.active {
        background: linear-gradient(135deg, rgba(56, 189, 248, 0.24), rgba(245, 196, 81, 0.14)) !important;
        border-color: rgba(56, 189, 248, 0.65) !important; color: #f8fafc !important;
      }
      .op-exp-tag-cnt {
        font-size: 10.5px !important; padding: 1px 6px !important; border-radius: 999px !important;
        background: rgba(255, 255, 255, 0.08) !important; color: #94a3b8 !important; font-weight: 700 !important;
      }
      .op-exp-tag-btn.active .op-exp-tag-cnt { background: rgba(56, 189, 248, 0.28) !important; color: #e0f2fe !important; }

      .op-exp-list { display: flex !important; flex-direction: column !important; gap: 8px !important; }
      .op-exp-card {
        border-radius: 12px !important; background: rgba(15, 23, 42, 0.76) !important;
        border: 1px solid rgba(148, 163, 184, 0.16) !important; overflow: hidden !important;
        transition: border-color 0.15s ease !important;
      }
      .op-exp-card.m-GET    { border-left: 3px solid #38bdf8 !important; }
      .op-exp-card.m-POST   { border-left: 3px solid #10b981 !important; }
      .op-exp-card.m-PUT    { border-left: 3px solid #f59e0b !important; }
      .op-exp-card.m-DELETE { border-left: 3px solid #f43f5e !important; }
      .op-exp-card.m-PATCH  { border-left: 3px solid #a78bfa !important; }
      .op-exp-card.is-open  { border-color: rgba(56, 189, 248, 0.45) !important; }

      .op-exp-head {
        display: flex !important; align-items: center !important; justify-content: space-between !important;
        gap: 10px !important; padding: 9px 12px !important; cursor: pointer !important; user-select: none !important;
      }
      .op-exp-head:hover { background: rgba(255, 255, 255, 0.03) !important; }
      .op-exp-head-left { display: flex !important; align-items: center !important; gap: 10px !important; min-width: 0 !important; flex: 1 !important; flex-wrap: wrap !important; }
      .op-exp-mtag {
        display: inline-flex !important; align-items: center !important; justify-content: center !important;
        min-width: 58px !important; height: 24px !important; padding: 0 8px !important; border-radius: 7px !important;
        font-size: 11px !important; font-weight: 800 !important; letter-spacing: 0.4px !important; flex-shrink: 0 !important;
      }
      .op-exp-mtag.GET    { background: rgba(56, 189, 248, 0.18) !important; color: #7dd3fc !important; border: 1px solid rgba(56, 189, 248, 0.42) !important; }
      .op-exp-mtag.POST   { background: rgba(16, 185, 129, 0.18) !important; color: #6ee7b7 !important; border: 1px solid rgba(16, 185, 129, 0.44) !important; }
      .op-exp-mtag.PUT    { background: rgba(245, 158, 11, 0.18) !important; color: #fcd34d !important; border: 1px solid rgba(245, 158, 11, 0.44) !important; }
      .op-exp-mtag.DELETE { background: rgba(244, 63, 94, 0.18) !important; color: #fda4af !important; border: 1px solid rgba(244, 63, 94, 0.44) !important; }
      .op-exp-mtag.PATCH  { background: rgba(167, 139, 250, 0.18) !important; color: #ddd6fe !important; border: 1px solid rgba(167, 139, 250, 0.44) !important; }
      .op-exp-path {
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
        font-size: 13px !important; font-weight: 700 !important; color: #f8fafc !important; word-break: break-all !important;
      }
      .op-exp-sum { font-size: 12px !important; color: #94a3b8 !important; }
      .op-exp-head-right { display: flex !important; align-items: center !important; gap: 6px !important; flex-shrink: 0 !important; }
      .op-exp-chev { color: #94a3b8 !important; font-size: 12px !important; transition: transform 0.16s ease !important; padding: 0 4px !important; }
      .op-exp-card.is-open .op-exp-chev { transform: rotate(180deg) !important; color: #38bdf8 !important; }

      .op-exp-body {
        display: none !important;
        padding: 12px 14px 14px !important;
        background: rgba(7, 11, 22, 0.72) !important;
        border-top: 1px solid rgba(148, 163, 184, 0.14) !important;
        flex-direction: column !important;
        gap: 10px !important;
      }
      .op-exp-card.is-open .op-exp-body { display: flex !important; }
      .op-exp-desc { font-size: 12.2px !important; color: #cbd5e1 !important; line-height: 1.5 !important; }
      .op-exp-params-grid { display: grid !important; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)) !important; gap: 8px !important; }
      .op-exp-param-item { display: flex !important; flex-direction: column !important; gap: 4px !important; }
      .op-exp-param-lbl { font-family: ui-monospace, Consolas, monospace !important; font-size: 11.5px !important; color: #cbd5e1 !important; }
      .op-exp-param-lbl span { color: #38bdf8 !important; font-size: 10.5px !important; }
      .op-exp-textarea {
        width: 100% !important; min-height: 110px !important; padding: 10px 12px !important; border-radius: 10px !important;
        background: #060a14 !important; color: #bae6fd !important; border: 1px solid rgba(148, 163, 184, 0.24) !important;
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace !important;
        font-size: 12.2px !important; line-height: 1.5 !important; box-sizing: border-box !important; resize: vertical !important;
      }
      .op-exp-actions { display: flex !important; flex-wrap: wrap !important; align-items: center !important; gap: 8px !important; }
      .op-exp-resp {
        display: none; border-radius: 10px; background: #050912; border: 1px solid rgba(56, 189, 248, 0.26); overflow: hidden;
      }
      .op-exp-resp.is-shown { display: block !important; }
      .op-exp-resp-bar {
        display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
        padding: 7px 11px; background: rgba(15, 23, 42, 0.85); border-bottom: 1px solid rgba(148, 163, 184, 0.14);
        font-family: ui-monospace, Consolas, monospace; font-size: 11.8px;
      }
      .op-exp-resp-pre {
        margin: 0; padding: 11px 12px; max-height: 300px; overflow: auto;
        font-family: ui-monospace, Consolas, monospace; font-size: 12px; line-height: 1.5; color: #e2e8f0; white-space: pre;
      }

      /* Swagger UI Container Clean Polish */
      .api-docs-page .swagger-ui { direction: ltr !important; text-align: left !important; color: #e2e8f0 !important; max-width: 1380px !important; margin: 0 auto !important; }
      .api-docs-page .swagger-ui .topbar { display: none !important; }
      .api-docs-page .swagger-ui .wrapper { padding: 0 !important; max-width: 100% !important; }
      .api-docs-page .swagger-ui .scheme-container {
        background: rgba(13, 19, 33, 0.85) !important; border: 1px solid rgba(148, 163, 184, 0.16) !important;
        border-radius: 14px !important; box-shadow: none !important; padding: 11px 15px !important; margin: 0 0 12px !important;
      }
      .api-docs-page .ant-tabs-nav-list { flex-wrap: wrap !important; gap: 4px 6px !important; }
      .api-docs-page .ant-tabs-nav-operations { display: none !important; }
      .api-docs-page .swagger-ui .btn.authorize { background: rgba(16, 185, 129, 0.16) !important; border-color: rgba(16, 185, 129, 0.5) !important; color: #6ee7b7 !important; }
      .api-docs-page .swagger-ui .btn.authorize svg { fill: #6ee7b7 !important; }

      @media (max-width: 768px) {
        #op-v77-api-studio, #op-v77-explorer { padding: 11px !important; border-radius: 14px !important; }
        .op-api-grid-2 { grid-template-columns: 1fr !important; }
        .op-exp-head { flex-wrap: wrap !important; }
      }
    `;
    document.head.appendChild(s);
  }

  function isWebSocketTabActive() {
    const activeTabs = Array.from(document.querySelectorAll(".api-docs-page .ant-tabs-tab-active, .api-docs-page [role='tab'][aria-selected='true']"));
    return activeTabs.some((t) => /WebSocket\s*events/i.test((t.textContent || "").trim()));
  }

  function renderExplorer() {
    const exp = document.getElementById("op-v77-explorer");
    if (!exp) return;

    if (isWebSocketTabActive()) {
      exp.classList.add("is-hidden");
      return;
    }
    exp.classList.remove("is-hidden");

    const fa = /[\u0600-\u06FF]/.test((document.body && document.body.innerText || "").slice(0, 500));
    const baseUrl = window.location.origin + getBasePath();
    const tagsBar = exp.querySelector(".op-exp-tags");
    const listBox = exp.querySelector(".op-exp-list");
    if (!tagsBar || !listBox) return;

    // 1) Render Tag Filter Pills
    const tagCounts = {};
    allOps.forEach((op) => { tagCounts[op.tag] = (tagCounts[op.tag] || 0) + 1; });

    tagsBar.innerHTML =
      `<button type="button" class="op-exp-tag-btn${!activeTag ? " active" : ""}" data-tag="">All <span class="op-exp-tag-cnt">${allOps.length}</span></button>` +
      allTags.map((tg) =>
        `<button type="button" class="op-exp-tag-btn${activeTag === tg ? " active" : ""}" data-tag="${escHtml(tg)}">${escHtml(tg)} <span class="op-exp-tag-cnt">${tagCounts[tg] || 0}</span></button>`
      ).join("");

    tagsBar.querySelectorAll(".op-exp-tag-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeTag = btn.dataset.tag || "";
        renderExplorer();
      });
    });

    // 2) Filter endpoints by activeTag, activeMethod & searchQuery
    const q = (searchQuery || "").trim().toLowerCase();
    const filtered = allOps.filter((op) => {
      if (!q && activeTag && op.tag !== activeTag) return false;
      if (q && activeTag && op.tag !== activeTag) {
        // When user types a global search, search across ALL tags automatically
      }
      if (activeMethod !== "ALL" && op.method !== activeMethod) return false;
      if (q && !(op.path.toLowerCase().includes(q) || op.summary.toLowerCase().includes(q) || op.tag.toLowerCase().includes(q) || op.description.toLowerCase().includes(q))) return false;
      return true;
    });

    const shown = filtered.slice(0, 80);
    if (!shown.length) {
      listBox.innerHTML = `<div style="padding:18px;text-align:center;color:#94a3b8;font-size:13px;">${fa ? "مسیری با این فیلتر پیدا نشد." : "No endpoints match the current filter."}</div>`;
      return;
    }

    listBox.innerHTML = shown.map((op, idx) => {
      const params = op.params || [];
      const hasBody = op.method !== "GET" && op.method !== "DELETE";
      const bodyStr = op.bodySample !== null ? JSON.stringify(op.bodySample, null, 2) : (hasBody ? "{}" : "");
      return `
        <div class="op-exp-card m-${op.method}" data-idx="${idx}">
          <div class="op-exp-head">
            <div class="op-exp-head-left">
              <span class="op-exp-mtag ${op.method}">${op.method}</span>
              <span class="op-exp-path">${escHtml(op.path)}</span>
              <span class="op-exp-sum">${escHtml(op.summary || op.tag)}</span>
            </div>
            <div class="op-exp-head-right">
              <button type="button" class="op-api-btn gold op-exp-sdk-btn" style="height:26px!important;padding:0 9px!important;font-size:11px!important;">SDK</button>
              <span class="op-exp-chev">▼</span>
            </div>
          </div>
          <div class="op-exp-body">
            ${op.description ? `<div class="op-exp-desc">${escHtml(op.description)}</div>` : ""}
            ${params.length ? `
              <div class="op-exp-params-grid">
                ${params.map((pm) => `
                  <div class="op-exp-param-item">
                    <label class="op-exp-param-lbl">${escHtml(pm.name)}${pm.required ? '<b style="color:#fb7185;">*</b>' : ""} <span>(${escHtml(pm.in || "query")})</span></label>
                    <input type="text" class="op-api-inp op-exp-param-inp" data-pname="${escHtml(pm.name)}" data-pin="${escHtml(pm.in || "query")}" placeholder="${escHtml(pm.description || pm.name)}" />
                  </div>
                `).join("")}
              </div>
            ` : ""}
            ${hasBody ? `
              <div>
                <div class="op-exp-param-lbl" style="margin-bottom:4px;">Request Body <span>(application/json)</span></div>
                <textarea class="op-exp-textarea">${escHtml(bodyStr)}</textarea>
              </div>
            ` : ""}
            <div class="op-exp-actions">
              <button type="button" class="op-api-btn emerald op-exp-run-btn">${fa ? "▶ اجرای زنده (Execute)" : "▶ Execute Live"}</button>
              <button type="button" class="op-api-btn op-exp-copy-url-btn">${fa ? "کپی URL" : "Copy URL"}</button>
              <button type="button" class="op-api-btn gold op-exp-sdk2-btn">${fa ? "ساخت کد SDK" : "Build SDK Code"}</button>
            </div>
            <div class="op-exp-resp">
              <div class="op-exp-resp-bar">
                <span class="op-exp-resp-status"></span>
                <button type="button" class="op-api-btn op-exp-resp-copy" style="height:24px!important;padding:0 8px!important;font-size:11px!important;">${fa ? "کپی پاسخ" : "Copy JSON"}</button>
              </div>
              <pre class="op-exp-resp-pre"></pre>
            </div>
          </div>
        </div>
      `;
    }).join("") + (filtered.length > shown.length ? `<div style="text-align:center;color:#94a3b8;font-size:12px;padding:6px;">Showing ${shown.length} of ${filtered.length} — narrow by group or search above.</div>` : "");

    // Wire events for each rendered card
    listBox.querySelectorAll(".op-exp-card").forEach((card) => {
      const op = shown[parseInt(card.dataset.idx, 10)];
      if (!op) return;

      const collectInputs = () => {
        const pVals = {}, qVals = {};
        card.querySelectorAll(".op-exp-param-inp").forEach((inp) => {
          const v = inp.value.trim();
          if (inp.dataset.pin === "path") pVals[inp.dataset.pname] = v;
          else qVals[inp.dataset.pname] = v;
        });
        const ta = card.querySelector(".op-exp-textarea");
        let bodyVal = op.bodySample;
        if (ta) {
          try { bodyVal = JSON.parse(ta.value); } catch (_) { bodyVal = ta.value; }
        }
        return { url: buildFullUrl(op.path, pVals, qVals), bodyVal, rawBody: ta ? ta.value : "" };
      };

      const openSdkForOp = () => {
        const { url, bodyVal } = collectInputs();
        activeSdkOp = { method: op.method, path: op.path, resolvedUrl: url, summary: op.summary, bodySample: bodyVal };
        const sdkBox = document.getElementById("op-v77-sdk-box");
        if (sdkBox) {
          sdkBox.classList.remove("is-collapsed");
          if (window.__opV77RenderSdk) window.__opV77RenderSdk();
          sdkBox.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
      };

      card.querySelector(".op-exp-head").addEventListener("click", (ev) => {
        if (ev.target.closest(".op-exp-sdk-btn")) return;
        card.classList.toggle("is-open");
      });
      card.querySelector(".op-exp-sdk-btn").addEventListener("click", (ev) => { ev.stopPropagation(); openSdkForOp(); });
      card.querySelector(".op-exp-sdk2-btn").addEventListener("click", openSdkForOp);
      card.querySelector(".op-exp-copy-url-btn").addEventListener("click", (ev) => {
        copyTxt(collectInputs().url, ev.currentTarget, fa ? "کپی شد ✓" : "Copied ✓");
      });

      card.querySelector(".op-exp-run-btn").addEventListener("click", async (ev) => {
        const btn = ev.currentTarget;
        const old = btn.textContent;
        btn.textContent = fa ? "در حال ارسال..." : "Executing...";
        const { url, rawBody } = collectInputs();
        const respWrap = card.querySelector(".op-exp-resp");
        const stEl = card.querySelector(".op-exp-resp-status");
        const preEl = card.querySelector(".op-exp-resp-pre");
        const t0 = performance.now();
        try {
          const hdrs = { Accept: "application/json" };
          const tok = getStoredToken();
          if (tok) hdrs.Authorization = "Bearer " + tok;
          const opts = { method: op.method, headers: hdrs, credentials: "include" };
          if (op.method !== "GET" && op.method !== "DELETE" && rawBody.trim()) {
            hdrs["Content-Type"] = "application/json";
            opts.body = rawBody;
          }
          const r = await fetch(url, opts);
          const ms = Math.round(performance.now() - t0);
          const text = await r.text();
          let pretty = text;
          try { pretty = JSON.stringify(JSON.parse(text), null, 2); } catch (_) {}
          respWrap.classList.add("is-shown");
          const okColor = r.ok ? "#6ee7b7" : "#fda4af";
          stEl.innerHTML = `<span style="color:${okColor};font-weight:800;">HTTP ${r.status} ${escHtml(r.statusText || "")}</span> <span style="color:#94a3b8;">• ${ms}ms • ${escHtml(url)}</span>`;
          preEl.textContent = pretty || "(empty response)";
        } catch (err) {
          respWrap.classList.add("is-shown");
          stEl.innerHTML = `<span style="color:#fda4af;font-weight:800;">NETWORK ERROR</span>`;
          preEl.textContent = String(err);
        }
        btn.textContent = old;
      });

      card.querySelector(".op-exp-resp-copy").addEventListener("click", (ev) => {
        const preEl = card.querySelector(".op-exp-resp-pre");
        copyTxt(preEl ? preEl.textContent : "", ev.currentTarget, fa ? "کپی شد ✓" : "Copied ✓");
      });
    });
  }

  function mountApiStudio() {
    if (!isApiDocsRoute()) return;
    injectStyle();

    const host = document.querySelector(".api-docs-page .content-area") ||
                 document.querySelector(".api-docs-page") ||
                 document.querySelector(".swagger-ui")?.parentElement;
    if (!host) return;

    const fa = /[\u0600-\u06FF]/.test((document.body && document.body.innerText || "").slice(0, 500));
    const baseUrl = window.location.origin + getBasePath();

    if (!document.getElementById("op-v77-api-studio")) {
      const studio = document.createElement("section");
      studio.id = "op-v77-api-studio";
      studio.dir = fa ? "rtl" : "ltr";
      studio.innerHTML = `
        <div class="op-api-top-row">
          <div class="op-api-brand">
            <div class="op-api-badge-ico">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="16 18 22 12 16 6"></polyline><polyline points="8 6 2 12 8 18"></polyline>
              </svg>
            </div>
            <div>
              <div class="op-api-title">
                <span>OVER-PANEL API STUDIO</span>
                <span class="op-api-pro-pill">PRO REST v1</span>
                <span class="op-api-pro-pill cyan" id="op-v77-ep-count">LOADING SPEC...</span>
              </div>
              <div class="op-api-sub">${fa ? "مرکز اختصاصی مستندات، تست زنده تمام اندپوینت‌ها و سازنده کد SDK برای Over-Panel" : "Dedicated REST API Explorer, Live Endpoint Runner & Multi-Language SDK Builder"}</div>
            </div>
          </div>
          <div class="op-api-top-actions">
            <div class="op-api-url-pill" title="Base URL"><span>${escHtml(baseUrl)}</span></div>
            <button type="button" class="op-api-btn" id="op-v77-copy-base">${fa ? "کپی آدرس پایه" : "Copy Base URL"}</button>
            <button type="button" class="op-api-btn emerald" id="op-v77-ping-btn">${fa ? "تست زنده API" : "Ping API"}</button>
            <button type="button" class="op-api-btn gold" id="op-v77-sdk-toggle">${fa ? "سازنده کد SDK" : "SDK Builder"}</button>
          </div>
        </div>

        <div class="op-api-grid-2">
          <div class="op-api-box">
            <input type="password" class="op-api-inp" id="op-v77-tok-inp" placeholder="${fa ? "توکن API (اختیاری - اتصال خودکار به اجرای زنده)" : "API Bearer Token (auto-attached to Execute)"}" value="${escHtml(getStoredToken())}" />
            <button type="button" class="op-api-btn gold" id="op-v77-tok-apply">${fa ? "اعمال توکن" : "Apply Token"}</button>
            <button type="button" class="op-api-btn" id="op-v77-tok-clear">${fa ? "پاک" : "Clear"}</button>
          </div>
          <div class="op-api-box">
            <input type="search" class="op-api-inp" id="op-v77-search" placeholder="${fa ? "جستجوی سراسری در ۲۲۱ اندپوینت (مثلاً clients, inbounds, backup)..." : "Global search across all endpoints (e.g. clients, inbounds, backup)..."}" />
            <div class="op-api-method-pills" id="op-v77-methods">
              <button type="button" class="op-api-mpill active" data-m="ALL">ALL</button>
              <button type="button" class="op-api-mpill" data-m="GET">GET</button>
              <button type="button" class="op-api-mpill" data-m="POST">POST</button>
              <button type="button" class="op-api-mpill" data-m="PUT">PUT</button>
              <button type="button" class="op-api-mpill" data-m="DELETE">DEL</button>
            </div>
          </div>
        </div>

        <div class="op-api-sdk-wrap is-collapsed" id="op-v77-sdk-box">
          <div class="op-api-sdk-bar">
            <div style="display:flex;flex-wrap:wrap;align-items:center;gap:10px;">
              <span class="op-api-sdk-title" id="op-v77-sdk-title">GET /panel/api/server/status</span>
              <div class="op-api-sdk-tabs" id="op-v77-sdk-langs">
                <button type="button" class="op-api-mpill active" data-lang="curl">cURL</button>
                <button type="button" class="op-api-mpill" data-lang="python">Python</button>
                <button type="button" class="op-api-mpill" data-lang="node">Node.js</button>
                <button type="button" class="op-api-mpill" data-lang="php">PHP</button>
                <button type="button" class="op-api-mpill" data-lang="go">Go</button>
              </div>
            </div>
            <button type="button" class="op-api-btn active" id="op-v77-sdk-copy">${fa ? "کپی کد" : "Copy Code"}</button>
          </div>
          <pre class="op-api-sdk-pre" id="op-v77-sdk-code"></pre>
        </div>
      `;
      host.insertBefore(studio, host.firstChild);

      const renderSdk = () => {
        const tEl = document.getElementById("op-v77-sdk-title");
        const cEl = document.getElementById("op-v77-sdk-code");
        if (tEl) tEl.textContent = `${activeSdkOp.method} ${activeSdkOp.path}`;
        if (cEl) cEl.textContent = buildSnippet(activeLang, activeSdkOp, baseUrl, getStoredToken());
      };
      window.__opV77RenderSdk = renderSdk;
      renderSdk();

      studio.querySelector("#op-v77-copy-base").addEventListener("click", (ev) => copyTxt(baseUrl, ev.currentTarget, fa ? "کپی شد ✓" : "Copied ✓"));
      studio.querySelector("#op-v77-sdk-toggle").addEventListener("click", () => {
        studio.querySelector("#op-v77-sdk-box").classList.toggle("is-collapsed");
        renderSdk();
      });
      studio.querySelector("#op-v77-ping-btn").addEventListener("click", async (ev) => {
        const b = ev.currentTarget; const old = b.textContent;
        b.textContent = fa ? "در حال تست..." : "Testing...";
        const t0 = performance.now();
        try {
          const tok = getStoredToken();
          const r = await fetch(baseUrl + "panel/api/server/status", { headers: tok ? { Authorization: "Bearer " + tok } : {}, credentials: "include" });
          b.textContent = `HTTP ${r.status} • ${Math.round(performance.now() - t0)}ms ✓`;
        } catch (_) { b.textContent = fa ? "خطای اتصال ✗" : "Connection Error ✗"; }
        setTimeout(() => { b.textContent = old; }, 3200);
      });
      const tokInp = studio.querySelector("#op-v77-tok-inp");
      studio.querySelector("#op-v77-tok-apply").addEventListener("click", (ev) => {
        setStoredToken(tokInp.value); renderSdk();
        const b = ev.currentTarget; const old = b.textContent; b.textContent = fa ? "اعمال شد ✓" : "Applied ✓";
        setTimeout(() => { b.textContent = old; }, 1300);
      });
      studio.querySelector("#op-v77-tok-clear").addEventListener("click", () => { tokInp.value = ""; setStoredToken(""); renderSdk(); });
      studio.querySelectorAll("#op-v77-sdk-langs .op-api-mpill").forEach((btn) => {
        btn.addEventListener("click", () => {
          studio.querySelectorAll("#op-v77-sdk-langs .op-api-mpill").forEach((x) => x.classList.remove("active"));
          btn.classList.add("active");
          activeLang = btn.dataset.lang;
          renderSdk();
        });
      });
      studio.querySelector("#op-v77-sdk-copy").addEventListener("click", (ev) => {
        const cEl = document.getElementById("op-v77-sdk-code");
        copyTxt(cEl ? cEl.textContent : "", ev.currentTarget, fa ? "کپی شد ✓" : "Copied ✓");
      });
      studio.querySelector("#op-v77-search").addEventListener("input", (ev) => {
        searchQuery = ev.target.value || "";
        if (searchQuery.trim()) activeTag = "";
        renderExplorer();
      });
      studio.querySelectorAll("#op-v77-methods .op-api-mpill").forEach((btn) => {
        btn.addEventListener("click", () => {
          studio.querySelectorAll("#op-v77-methods .op-api-mpill").forEach((x) => x.classList.remove("active"));
          btn.classList.add("active");
          activeMethod = btn.dataset.m;
          renderExplorer();
        });
      });
    }

    // Mount Interactive Explorer directly right ABOVE Schemas (or right below Swagger tag tabs!)
    if (!document.getElementById("op-v77-explorer")) {
      const exp = document.createElement("section");
      exp.id = "op-v77-explorer";
      exp.innerHTML = '<div class="op-exp-tags"></div><div class="op-exp-list"></div>';
      const modelsSec = document.querySelector(".api-docs-page section.models");
      const swaggerRoot = document.querySelector(".api-docs-page .swagger-ui");
      if (modelsSec && modelsSec.parentElement) {
        modelsSec.parentElement.insertBefore(exp, modelsSec);
      } else if (swaggerRoot) {
        swaggerRoot.appendChild(exp);
      } else {
        const st = document.getElementById("op-v77-api-studio");
        if (st && st.parentElement) st.parentElement.insertBefore(exp, st.nextSibling);
      }
    }

    // Fetch live OpenAPI spec once and populate all 221 endpoints & 15 groups
    if (!specData && !window.__OP_V77_FETCHING_SPEC__) {
      window.__OP_V77_FETCHING_SPEC__ = true;
      fetch(baseUrl + "panel/api/openapi.json", { credentials: "include" })
        .then((r) => (r.ok ? r.json() : null))
        .then((spec) => {
          window.__OP_V77_FETCHING_SPEC__ = false;
          if (!spec || !spec.paths) return;
          specData = spec;
          const ops = [];
          const tagOrder = [];
          const seenTag = new Set();
          if (Array.isArray(spec.tags)) {
            spec.tags.forEach((t) => { if (t && t.name && !seenTag.has(t.name)) { seenTag.add(t.name); tagOrder.push(t.name); } });
          }
          Object.keys(spec.paths).forEach((p) => {
            const pathItem = spec.paths[p] || {};
            const commonParams = Array.isArray(pathItem.parameters) ? pathItem.parameters : [];
            ["get", "post", "put", "delete", "patch"].forEach((m) => {
              if (!pathItem[m]) return;
              const obj = pathItem[m];
              const tg = (Array.isArray(obj.tags) && obj.tags[0]) || "General";
              if (!seenTag.has(tg)) { seenTag.add(tg); tagOrder.push(tg); }
              const params = commonParams.concat(Array.isArray(obj.parameters) ? obj.parameters : []);
              // Auto-extract path params like {id} or :email if omitted in OpenAPI parameters array
              const pathNames = new Set(params.map((x) => x && x.name));
              (p.match(/\{([^}]+)\}/g) || []).forEach((tok) => {
                const nm = tok.slice(1, -1);
                if (!pathNames.has(nm)) params.unshift({ name: nm, in: "path", required: true });
              });
              ops.push({
                method: m.toUpperCase(),
                path: p,
                tag: tg,
                summary: obj.summary || "",
                description: obj.description || "",
                params,
                bodySample: extractRequestBodySample(obj)
              });
            });
          });
          allOps = ops;
          allTags = tagOrder;
          if (!activeTag && allTags.length) activeTag = allTags[0];
          const badge = document.getElementById("op-v77-ep-count");
          if (badge) badge.textContent = `${ops.length} ENDPOINTS • ${allTags.length} GROUPS`;
          const expEl = document.getElementById("op-v77-explorer");
          if (expEl && ops.length > 0) expEl.classList.add("is-ready");
          renderExplorer();
        })
        .catch(() => {
          window.__OP_V77_FETCHING_SPEC__ = false;
          const b = document.getElementById("op-v77-ep-count");
          if (b && /LOADING/i.test(b.textContent || "")) b.textContent = "OPENAPI 3.0";
        });
    } else if (specData) {
      const expEl = document.getElementById("op-v77-explorer");
      const expList = expEl ? expEl.querySelector(".op-exp-list") : null;
      if (expEl && allOps.length > 0) expEl.classList.add("is-ready");
      if (!expList || expList.children.length === 0) renderExplorer();
    }
  }

  // Sync automatically whenever user clicks any native Swagger Tag Tab (e.g. "REALITY watch", "Subscription Balancers", "Clients"...)
  document.addEventListener("click", (ev) => {
    if (!isApiDocsRoute()) return;
    if (ev.target && ev.target.closest && ev.target.closest("#op-v77-explorer, #op-v77-api-studio")) return;
    const tab = ev.target && ev.target.closest && ev.target.closest(".api-docs-page .ant-tabs-tab, .api-docs-page [role='tab']");
    if (tab) {
      const txt = (tab.textContent || "").trim();
      if (/WebSocket\s*events/i.test(txt)) {
        setTimeout(renderExplorer, 60);
        return;
      }
      if (/Over-Panel\s*API/i.test(txt)) {
        setTimeout(() => { mountApiStudio(); renderExplorer(); }, 100);
        return;
      }
      const match = allTags.find((tg) => tg.toLowerCase() === txt.toLowerCase());
      if (match) {
        activeTag = match;
        searchQuery = "";
        const inp = document.getElementById("op-v77-search");
        if (inp) inp.value = "";
        renderExplorer();
      }
    }
    setTimeout(mountApiStudio, 220);
  }, true);

  function runV77() {
    try { mountApiStudio(); } catch (e) { console.error("[OP-V77-API]", e); }
  }

  const pPush = history.pushState;
  history.pushState = function () { const r = pPush.apply(this, arguments); setTimeout(runV77, 160); setTimeout(runV77, 500); return r; };
  window.addEventListener("popstate", () => { setTimeout(runV77, 160); setTimeout(runV77, 500); });
  window.addEventListener("load", () => { runV77(); setTimeout(runV77, 450); });

  runV77();
  setTimeout(runV77, 450);
  setTimeout(runV77, 1100);
})();
/* === OP_V77_API_EXPLORER_END === */
/* === OP_V78_FINAL_STABILITY_START === */
(function () {
  if (window.__OP_V78_FINAL_STABILITY__) return;
  window.__OP_V78_FINAL_STABILITY__ = true;

  const STYLE_ID = "ov-v78-final-stability-style";
  const isMobile = () => window.innerWidth <= 768;

  function injectV78Style() {
    let s = document.getElementById(STYLE_ID);
    if (s) {
      if (document.head.lastElementChild !== s) document.head.appendChild(s);
      return;
    }
    s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      /* =====================================================================
         1) ZERO BOTTOM-PEEK FLASH DURING "در حال بارگذاری..." / LOADING SPINNER
         ===================================================================== */
      main:has(.ant-spin-nested-loading > div > .ant-spin-spinning) .op-v78-overview-root,
      main:has(.ant-spin-container.ant-spin-blur) .op-v78-overview-root,
      .ant-layout-content:has(.ant-spin-nested-loading > div > .ant-spin-spinning) .op-v78-overview-root,
      .ant-layout-content:has(.ant-spin-container.ant-spin-blur) .op-v78-overview-root {
        opacity: 0 !important;
        visibility: hidden !important;
        max-height: 0 !important;
        overflow: hidden !important;
        margin: 0 !important;
        padding: 0 !important;
        pointer-events: none !important;
      }
      .op-v78-overview-root {
        transition: opacity 0.14s ease !important;
      }

      /* =====================================================================
         2) API STUDIO FINAL POLISH: HIDE DUPLICATE OLD SWAGGER HEADER/TABS
            BELOW OUR INTERACTIVE EXPLORER (KEEPS WEBSOCKET TAB & SCHEMAS!)
         ===================================================================== */
      .api-docs-page:has(#op-v77-explorer.is-ready:not(.is-hidden)) .swagger-ui .information-container,
      .api-docs-page:has(#op-v77-explorer.is-ready:not(.is-hidden)) .swagger-ui .scheme-container,
      .api-docs-page:has(#op-v77-explorer.is-ready:not(.is-hidden)) .swagger-ui .ant-tabs-nav,
      .api-docs-page:has(#op-v77-explorer.is-ready:not(.is-hidden)) .swagger-ui .opblock-tag-section {
        display: none !important;
      }
      .api-docs-page #op-v77-explorer + section.models,
      .api-docs-page .swagger-ui section.models {
        margin-top: 14px !important;
      }

      /* =====================================================================
         3) MOBILE-ONLY (<= 768px): CLEAN CLIENTS/INBOUNDS OVERVIEW & .op-acc-tbl
            - Fixes clipped "کلا..." header inside custom card inner table
            - Hides redundant native mobile list rows when custom overview is active
              (kept clickable off-screen so mobile edit pencil & + bridges keep working!)
         ===================================================================== */
      @media (max-width: 768px) {
        .op-acc-tbl,
        .op-v78-acc-wrap {
          display: block !important;
          width: 100% !important;
          max-width: 100% !important;
          overflow-x: auto !important;
          overflow-y: hidden !important;
          -webkit-overflow-scrolling: touch !important;
          touch-action: pan-x pan-y !important;
          box-sizing: border-box !important;
        }
        .op-acc-tbl table,
        .op-v78-acc-wrap table,
        table.op-acc-tbl {
          display: table !important;
          width: max-content !important;
          min-width: 100% !important;
          max-width: none !important;
          table-layout: auto !important;
          border-collapse: collapse !important;
        }
        .op-acc-tbl th,
        .op-acc-tbl td,
        .op-v78-acc-wrap th,
        .op-v78-acc-wrap td {
          white-space: nowrap !important;
          word-break: keep-all !important;
          overflow-wrap: normal !important;
          padding: 8px 10px !important;
          font-size: 11.5px !important;
          vertical-align: middle !important;
        }

        /* Off-screen hide redundant native mobile list rows (keeps DOM & ⋮/edit intact!) */
        .op-v78-mobile-dup-hidden {
          position: fixed !important;
          left: -2400px !important;
          top: 0 !important;
          width: 390px !important;
          height: auto !important;
          max-height: none !important;
          min-height: 0 !important;
          opacity: 0 !important;
          overflow: visible !important;
          pointer-events: none !important;
          z-index: -1 !important;
          margin: 0 !important;
          padding: 0 !important;
        }
      }
    `;
    document.head.appendChild(s);
  }

  function isInboundsOrClientsPath() {
    return /\/(inbounds|clients)(\/|$)/i.test(window.location.pathname || "");
  }

  function tagOverviewAndMobileLists() {
    if (!isInboundsOrClientsPath()) return;
    const main = document.querySelector("main, .ant-layout-content");
    if (!main) return;

    // 1) Locate custom Clients Overview / Inbounds Overview container rendered by overpanel-brand
    let overviewRoot = main.querySelector(".op-v78-overview-root");
    if (!overviewRoot || !document.contains(overviewRoot)) {
      const marker = Array.from(main.querySelectorAll("div, section, span, h1, h2, h3")).find((el) => {
        if (el.children.length > 3) return false;
        const t = (el.textContent || "").trim();
        return t.length > 3 && t.length <= 48 &&
          /^(Clients Overview|Inbounds Overview|نمای کلی کلاینت‌ها|نمای کلی اینباندها|نمای کلی ورودی‌ها)$/i.test(t);
      });
      if (marker) {
        let cur = marker.parentElement;
        while (cur && cur.parentElement && cur.parentElement !== main) {
          // Stop before wrapping the native AntD card or top stats card
          if (cur.parentElement.querySelector(".ant-spin-nested-loading, .ant-table-wrapper")) break;
          cur = cur.parentElement;
        }
        if (cur && cur !== main && !cur.querySelector(".ant-spin-nested-loading")) {
          cur.classList.add("op-v78-overview-root");
          overviewRoot = cur;
        }
      }
    }

    // 2) Ensure inner client tables inside overview cards wrap cleanly for horizontal swipe on mobile
    if (isMobile()) {
      main.querySelectorAll(".op-acc-tbl, .op-v78-overview-root table").forEach((el) => {
        const wrap = el.tagName === "TABLE" ? el.parentElement : el;
        if (wrap && !wrap.closest(".ant-table")) wrap.classList.add("op-v78-acc-wrap");
      });

      // 3) Hide redundant native mobile list rows ("انتخاب همه" / "Select all" + "#1 direct_...")
      //    ONLY when the rich custom Clients/Inbounds Overview card is actively present!
      if (overviewRoot && overviewRoot.offsetHeight > 80) {
        main.querySelectorAll(".ant-card").forEach((card) => {
          if (overviewRoot.contains(card) || card.contains(overviewRoot)) return;
          const txt = (card.textContent || "");
          const hasSelectAll = /انتخاب همه|Select all/i.test(txt);
          const hasNativeRow = /#\d+\s+[a-zA-Z0-9._-]+/.test(txt);
          if (!hasSelectAll && !hasNativeRow) return;

          // Keep the top toolbar (+ / search) visible if present; hide ONLY the duplicate list rows below it!
          const selectEl = Array.from(card.querySelectorAll("label, div, span")).find((el) => {
            const s = (el.textContent || "").trim();
            return s.length <= 24 && /^(انتخاب همه|Select all)$/i.test(s);
          });
          if (selectEl) {
            let rowBlock = selectEl.closest("div");
            while (rowBlock && rowBlock.parentElement && rowBlock.parentElement !== card) {
              if (rowBlock.parentElement.querySelector("input[type='search'], .ant-input-search, input[placeholder*='جستجو'], input[placeholder*='Search']")) break;
              rowBlock = rowBlock.parentElement;
            }
            if (rowBlock && rowBlock !== card && !rowBlock.querySelector("input[placeholder*='جستجو'], input[placeholder*='Search']")) {
              rowBlock.classList.add("op-v78-mobile-dup-hidden");
              let sib = rowBlock.nextElementSibling;
              while (sib) {
                if (!sib.contains(overviewRoot)) sib.classList.add("op-v78-mobile-dup-hidden");
                sib = sib.nextElementSibling;
              }
            }
          }
        });
      }
    }
  }

  function runV78() {
    try {
      injectV78Style();
      tagOverviewAndMobileLists();
    } catch (e) {
      console.error("[OP-V78]", e);
    }
  }

  const pPush = history.pushState;
  history.pushState = function () {
    const r = pPush.apply(this, arguments);
    setTimeout(runV78, 80);
    setTimeout(runV78, 350);
    setTimeout(runV78, 850);
    return r;
  };
  window.addEventListener("popstate", () => { setTimeout(runV78, 120); setTimeout(runV78, 450); });
  window.addEventListener("load", () => { runV78(); setTimeout(runV78, 450); });
  document.addEventListener("click", () => { setTimeout(runV78, 120); setTimeout(runV78, 420); }, true);

  runV78();
  setTimeout(runV78, 350);
})();
/* === OP_V78_FINAL_STABILITY_END === */
/* === OP_V79_MOBILE_POLISH_START === */
(function () {
  if (window.__OP_V79_MOBILE_POLISH__) return;
  window.__OP_V79_MOBILE_POLISH__ = true;

  const STYLE_ID = "ov-v79-mobile-polish-style";
  const isMobile = () => window.innerWidth <= 768;

  function injectV79Style() {
    let s = document.getElementById(STYLE_ID);
    if (s) {
      if (document.head.lastElementChild !== s) document.head.appendChild(s);
      return;
    }
    s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      @media (max-width: 768px) {
        /* 1) STABLE MOBILE DRAWER: Hide jumping "• OVER •" pill, keep BOTH "مستندات API" & "نمایندگان" ALWAYS visible */
        html body .ant-drawer.op-m22-drawer .op-v79-over-pill-gone {
          display: none !important;
        }
        html body .ant-drawer.op-m22-drawer .drawer-menu.ant-menu,
        html body .ant-drawer.op-m22-drawer ul.ant-menu {
          height: auto !important;
          max-height: none !important;
          overflow: visible !important;
          flex: 0 0 auto !important;
        }
        html body .ant-drawer.op-m22-drawer .op-sider-resellers-nav {
          position: relative !important;
          left: auto !important;
          top: auto !important;
          opacity: 1 !important;
          visibility: visible !important;
          pointer-events: auto !important;
          flex-shrink: 0 !important;
        }

        /* 2) OFF-SCREEN HIDE REDUNDANT NATIVE MOBILE LIST ROWS (KEEPS + & ⋮ CLICKABLE!) */
        .op-v79-sr-hidden {
          position: fixed !important;
          left: -2400px !important;
          top: 0 !important;
          width: 390px !important;
          height: auto !important;
          max-height: none !important;
          min-height: 0 !important;
          opacity: 0 !important;
          overflow: visible !important;
          pointer-events: none !important;
          z-index: -1 !important;
          margin: 0 !important;
          padding: 0 !important;
        }

        /* 3) SINGLE-LINE FILTER PILLS (INLINE GREEN DOT FOR "آنلاین" & NO 2-LINE WRAP FOR "اتمام حجم") */
        .op-v79-filter-strip {
          display: flex !important;
          flex-direction: row !important;
          flex-wrap: nowrap !important;
          align-items: center !important;
          gap: 6px !important;
          width: 100% !important;
          max-width: 100% !important;
          overflow-x: auto !important;
          overflow-y: hidden !important;
          -webkit-overflow-scrolling: touch !important;
          touch-action: pan-x pan-y !important;
          scrollbar-width: none !important;
          padding: 6px 8px !important;
          box-sizing: border-box !important;
        }
        .op-v79-filter-strip::-webkit-scrollbar { display: none !important; }
        .op-v79-filter-strip > * {
          display: inline-flex !important;
          flex-direction: row !important;
          flex-wrap: nowrap !important;
          align-items: center !important;
          justify-content: center !important;
          gap: 5px !important;
          flex: 0 0 auto !important;
          width: auto !important;
          min-width: max-content !important;
          height: 32px !important;
          min-height: 32px !important;
          padding: 0 11px !important;
          font-size: 11.5px !important;
          line-height: 1 !important;
          white-space: nowrap !important;
          word-break: keep-all !important;
        }
        .op-v79-filter-strip > * * {
          white-space: nowrap !important;
          word-break: keep-all !important;
          line-height: 1.1 !important;
        }
        .op-v79-filter-strip > * > span,
        .op-v79-filter-strip > * > i,
        .op-v79-filter-strip > * > div,
        .op-v79-filter-strip > * > b {
          display: inline-flex !important;
          align-items: center !important;
          justify-content: center !important;
          flex-shrink: 0 !important;
          margin: 0 !important;
          vertical-align: middle !important;
        }

        /* 4) INNER CLIENT TABLE INSIDE CARD: CLEAN SWIPE + COMPACT ACTION ICONS (ZERO "...d" CLIP!) */
        .op-v79-tbl-scroll {
          display: block !important;
          width: 100% !important;
          max-width: 100% !important;
          min-width: 0 !important;
          overflow-x: auto !important;
          overflow-y: hidden !important;
          -webkit-overflow-scrolling: touch !important;
          touch-action: pan-x pan-y !important;
          box-sizing: border-box !important;
          scrollbar-width: thin !important;
        }
        .op-v79-tbl-scroll > table {
          width: max-content !important;
          min-width: 100% !important;
          max-width: none !important;
          table-layout: auto !important;
          border-collapse: collapse !important;
        }
        .op-v79-tbl-scroll th,
        .op-v79-tbl-scroll td {
          white-space: nowrap !important;
          word-break: keep-all !important;
          overflow-wrap: normal !important;
          padding: 8px 8px !important;
          font-size: 11.5px !important;
          vertical-align: middle !important;
        }
        /* Compact the 6 action icon buttons in "عملیات" so Client Name fits visibly on mobile */
        .op-v79-tbl-scroll td button,
        .op-v79-tbl-scroll td .ant-btn {
          min-width: 26px !important;
          height: 26px !important;
          padding: 0 5px !important;
          margin: 0 1px !important;
        }
        .op-v79-tbl-scroll td svg {
          width: 13.5px !important;
          height: 13.5px !important;
        }
      }
    `;
    document.head.appendChild(s);
  }

  function findCustomOverviewRoot(main) {
    if (!main) return null;
    // Anchor #1: The custom search input ("جستجوی نام اینباند، کلاینت یا توضیحات..." / "Search inbound, client or note...")
    let anchor = Array.from(main.querySelectorAll("input")).find((inp) => {
      const ph = (inp.getAttribute("placeholder") || "").toLowerCase();
      return /اینباند.*کلاینت|search\s+inbound|client\s+or\s+note|کلاینت یا توضیحات/i.test(ph);
    });
    // Anchor #2: Fallback to "باز کردن همه" / "Expand All" or "محدودیت کاربر تانل" / "Tunnel IP Limit" button
    if (!anchor) {
      anchor = Array.from(main.querySelectorAll("button, [role='button'], div")).find((el) => {
        if (el.children.length > 2) return false;
        const t = (el.textContent || "").trim();
        return /^(باز کردن همه|Expand All|محدودیت کاربر تانل|Tunnel IP Limit)$/i.test(t);
      });
    }
    if (!anchor) return null;

    // Walk up to the top-level custom overview block (stopping right before <main> or any parent holding a native .ant-card with "انتخاب همه")
    let cur = anchor.parentElement;
    while (cur && cur.parentElement && cur.parentElement !== main) {
      const parent = cur.parentElement;
      const parentHasNativeCard = Array.from(parent.children).some((ch) => {
        if (ch === cur) return false;
        return /انتخاب همه|Select all/i.test(ch.textContent || "") || !!ch.querySelector(".ant-spin-nested-loading, .ant-table-wrapper");
      });
      if (parentHasNativeCard) break;
      cur = parent;
    }
    if (cur && cur !== main) {
      cur.classList.add("op-v78-overview-root", "op-v79-overview-root");
      return cur;
    }
    return null;
  }

  function fixMobileDrawerStable() {
    if (!isMobile()) return;
    const db = document.querySelector(".ant-drawer.op-m22-drawer .ant-drawer-body, .ant-drawer .ant-drawer-body");
    if (!db) return;

    // 1) Hide the jumping "• OVER •" pill above the brand card
    Array.from(db.children).forEach((ch) => {
      if (ch.classList.contains("op-m22-brand-card") || ch.classList.contains("op-m22-tile-grid") || ch.classList.contains("op-m22-lang-bar")) return;
      const txt = (ch.textContent || "").replace(/\s+/g, " ").trim();
      if (/^[•·\s]*OVER[•·\s]*$/i.test(txt)) ch.classList.add("op-v79-over-pill-gone");
    });

    // 2) Keep "نمایندگان" ALWAYS positioned cleanly right before the 6-tile grid (never trapped after .op-m22-lang-bar!)
    const resBtn = db.querySelector(".op-sider-resellers-nav");
    const tileGrid = db.querySelector(".op-m22-tile-grid");
    if (resBtn) {
      resBtn.classList.remove("op-v72-sr-hidden", "op-v79-sr-hidden", "op-v72-gone");
      if (tileGrid && tileGrid.parentElement === db && resBtn.nextElementSibling !== tileGrid) {
        try { db.insertBefore(resBtn, tileGrid); } catch (_) {}
      }
    }
  }

  function fixMobileClientsAndInbounds() {
    if (!isMobile()) return;
    if (!/\/(inbounds|clients)(\/|$)/i.test(window.location.pathname || "")) return;

    const main = document.querySelector("main, .ant-layout-content");
    if (!main) return;

    const overview = findCustomOverviewRoot(main);
    if (!overview) return;

    // 1) Fix the filter pill strip ("همه 1 | آنلاین 0 | فعال 1 | غیرفعال 0 | اتمام حجم 0") — works for ANY tag & ANY language!
    const allEls = Array.from(overview.querySelectorAll("div, section, nav, ul"));
    for (const box of allEls) {
      if (box.classList.contains("op-v79-filter-strip")) continue;
      const kids = Array.from(box.children).filter((k) => k.nodeType === 1 && getComputedStyle(k).display !== "none");
      if (kids.length >= 4 && kids.length <= 8) {
        const shortCounterKids = kids.filter((k) => {
          const t = (k.textContent || "").replace(/\s+/g, " ").trim();
          return t.length > 0 && t.length <= 28 && /\d/.test(t);
        });
        if (shortCounterKids.length >= 4) {
          box.classList.add("op-v79-filter-strip");
          break;
        }
      }
    }

    // 2) Wrap/style EVERY inner table inside overviewRoot for smooth horizontal swipe (fixes "...d" clipping!)
    overview.querySelectorAll("table").forEach((tbl) => {
      const parent = tbl.parentElement;
      if (parent && parent !== overview) {
        parent.classList.add("op-v79-tbl-scroll");
      }
    });

    // 3) Hide redundant native mobile list rows ("انتخاب همه" / "Select all" + native client/inbound card rows)
    //    while keeping the top toolbar (+ button) usable and native rows clickable off-screen!
    if (overview.offsetHeight > 80) {
      main.querySelectorAll(".ant-card").forEach((card) => {
        if (overview.contains(card) || card.contains(overview)) return;
        const txt = card.textContent || "";
        if (!/انتخاب همه|Select all/i.test(txt)) return;

        // Find the checkbox/label container for "انتخاب همه" / "Select all"
        const selectNode = Array.from(card.querySelectorAll("label, div, span")).find((el) => {
          const t = (el.textContent || "").trim();
          return t.length <= 24 && /^(انتخاب همه|Select all)$/i.test(t);
        });
        if (!selectNode) return;

        // Walk up until the direct child of .ant-card-body (or the block right below the search/toolbar row)
        const cardBody = card.querySelector(".ant-card-body") || card;
        let block = selectNode;
        while (block.parentElement && block.parentElement !== cardBody) {
          if (block.parentElement.querySelector("input[placeholder*='جستجو'], input[placeholder*='Search'], .anticon-plus")) break;
          block = block.parentElement;
        }
        if (block && block !== cardBody && !block.querySelector(".anticon-plus")) {
          block.classList.add("op-v79-sr-hidden");
          let sib = block.nextElementSibling;
          while (sib) {
            if (!sib.contains(overview)) sib.classList.add("op-v79-sr-hidden");
            sib = sib.nextElementSibling;
          }
        }
      });
    }
  }

  function runV79() {
    try {
      injectV79Style();
      if (!isMobile()) return;
      fixMobileDrawerStable();
      fixMobileClientsAndInbounds();
    } catch (e) {
      console.error("[OP-V79]", e);
    }
  }

  // Direct-child portal observer for instant drawer stabilization (0% idle CPU!)
  if (document.body) {
    const o = new MutationObserver(() => {
      if (!isMobile()) return;
      setTimeout(fixMobileDrawerStable, 30);
      setTimeout(fixMobileDrawerStable, 220);
    });
    o.observe(document.body, { childList: true, subtree: false });
  }

  const pPush = history.pushState;
  history.pushState = function () {
    const r = pPush.apply(this, arguments);
    setTimeout(runV79, 90);
    setTimeout(runV79, 360);
    setTimeout(runV79, 850);
    return r;
  };
  window.addEventListener("popstate", () => { setTimeout(runV79, 120); setTimeout(runV79, 450); });
  window.addEventListener("load", () => { runV79(); setTimeout(runV79, 450); });
  document.addEventListener("click", () => { setTimeout(runV79, 90); setTimeout(runV79, 320); }, true);

  runV79();
  setTimeout(runV79, 350);
})();
/* === OP_V79_MOBILE_POLISH_END === */
/* === OP_V80_API_RESELLER_FIX_START === */
(function () {
  if (window.__OP_V80_API_RESELLER_FIX__) return;
  window.__OP_V80_API_RESELLER_FIX__ = true;

  const STYLE_ID = "ov-v80-api-reseller-style";

  function injectV80Style() {
    let s = document.getElementById(STYLE_ID);
    if (s) {
      if (document.head.lastElementChild !== s) document.head.appendChild(s);
      return;
    }
    s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      /* Keep API Studio children immune to external theme/flex collapsing */
      #op-v77-api-studio {
        display: flex !important;
        flex-direction: column !important;
        visibility: visible !important;
        opacity: 1 !important;
        height: auto !important;
        min-height: 0 !important;
        overflow: visible !important;
      }
      #op-v77-api-studio > .op-api-top-row,
      #op-v77-api-studio > .op-api-grid-2 {
        display: flex !important;
        visibility: visible !important;
        opacity: 1 !important;
      }
      #op-v77-api-studio > .op-api-grid-2 {
        display: grid !important;
      }
      /* Hide empty unready explorer so it never leaves a blank border box */
      #op-v77-explorer:not(.is-ready) {
        display: none !important;
      }
      /* Force-hide stale inline Resellers view when user navigated to another page (e.g. Clients!) */
      .op-v80-reseller-stale-hidden {
        display: none !important;
      }
    `;
    document.head.appendChild(s);
  }

  // Track whether the user explicitly opened Resellers inline view
  window.__opV80ResellerActive = false;

  function findInlineResellerContainers() {
    const out = new Set();
    document.querySelectorAll(".op-v40-res-root, #op-reseller-root, #op-resellers-page, [data-op-reseller-view='1']").forEach((el) => out.add(el));
    const main = document.querySelector("main, .ant-layout-content");
    if (main) {
      Array.from(main.querySelectorAll("h1, h2, h3, div")).forEach((el) => {
        if (el.children.length > 3) return;
        const t = (el.textContent || "").trim();
        if (t.length > 8 && t.length <= 64 && /سیستم جامع مدیریت نمایندگان|Over-Panel Reseller Management|Reseller Management System/i.test(t)) {
          // Walk up to the top-level injected Reseller container directly inside main (never hide main or Clients cards!)
          let cur = el.parentElement;
          while (cur && cur.parentElement && cur.parentElement !== main) {
            if (cur.classList.contains("op-v40-res-root")) break;
            if (cur.parentElement.querySelector(".op-v79-overview-root, .ant-spin-nested-loading, .ant-table-wrapper")) break;
            cur = cur.parentElement;
          }
          if (cur && cur !== main && !cur.querySelector(".op-v79-overview-root, .ant-spin-nested-loading")) {
            out.add(cur);
          }
        }
      });
    }
    return Array.from(out);
  }

  function syncResellerVisibility() {
    const path = (window.location.pathname || "").toLowerCase();
    const isResellerUrl = /\/reseller/i.test(path);
    const shouldShow = isResellerUrl || !!window.__opV80ResellerActive;

    const containers = findInlineResellerContainers();
    containers.forEach((el) => {
      // v87: Only hide stale inline Reseller block on /clients or /inbounds when Resellers was NOT clicked
      const onClientsOrInb = /\/(clients|inbounds)(\/|$)/i.test(path);
      el.classList.toggle("op-v80-reseller-stale-hidden", onClientsOrInb && !shouldShow);
    });
  }

  // If /panel/api-docs is stuck on "LOADING SPEC..." for >1.8s (e.g. React remounted studio), self-heal it once!
  function verifyApiStudioHealth() {
    if (!/\/api-docs(\/|$)/i.test(window.location.pathname || "")) return;
    const studio = document.getElementById("op-v77-api-studio");
    if (!studio) return;
    const topRow = studio.querySelector(".op-api-top-row");
    const badge = document.getElementById("op-v77-ep-count");
    const exp = document.getElementById("op-v77-explorer");
    // If studio got corrupted/emptied by a React reconciliation pass, remove it so v77 cleanly remounts it
    if (!topRow || topRow.children.length < 2) {
      studio.remove();
      if (exp) exp.remove();
      window.__OP_V77_FETCHING_SPEC__ = false;
      return;
    }
    if (exp && exp.querySelectorAll(".op-exp-card").length > 0) {
      exp.classList.add("is-ready");
    } else if (badge && /LOADING SPEC/i.test(badge.textContent || "") && !window.__OP_V77_FETCHING_SPEC__) {
      // Trigger clean retry
      studio.remove();
      if (exp) exp.remove();
    }
  }

  // Detect explicit clicks on Resellers vs any other panel navigation item
  document.addEventListener("click", (ev) => {
    const t = ev.target;
    if (!t || !t.closest) return;
    if (t.closest(".op-sider-resellers-nav")) {
      window.__opV80ResellerActive = true;
      setTimeout(syncResellerVisibility, 40);
      setTimeout(syncResellerVisibility, 240);
      return;
    }
    if (t.closest("aside.ant-layout-sider .ant-menu-item, .ant-drawer .ant-menu-item, .op-m22-tile")) {
      window.__opV80ResellerActive = false;
      setTimeout(syncResellerVisibility, 30);
      setTimeout(syncResellerVisibility, 260);
    }
  }, true);

  let lastPath80 = window.location.pathname;
  function onRouteChange80() {
    if (window.location.pathname !== lastPath80) {
      lastPath80 = window.location.pathname;
      if (!/\/reseller/i.test(lastPath80)) window.__opV80ResellerActive = false;
    }
    injectV80Style();
    syncResellerVisibility();
    setTimeout(verifyApiStudioHealth, 1800);
  }

  const pPush = history.pushState;
  history.pushState = function () {
    const r = pPush.apply(this, arguments);
    onRouteChange80();
    setTimeout(syncResellerVisibility, 300);
    return r;
  };
  window.addEventListener("popstate", onRouteChange80);
  window.addEventListener("load", () => {
    injectV80Style();
    syncResellerVisibility();
    setTimeout(verifyApiStudioHealth, 2200);
  });

  injectV80Style();
  syncResellerVisibility();
  setTimeout(verifyApiStudioHealth, 2200);
})();
/* === OP_V80_API_RESELLER_FIX_END === */
/* === OP_V81_STABILITY_START === */
(function () {
  if (window.__OP_V81_STABILITY__) return;
  window.__OP_V81_STABILITY__ = true;

  const STYLE_ID = "ov-v81-stability-style";
  function injectV81Style() {
    let s = document.getElementById(STYLE_ID);
    if (s) {
      if (document.head.lastElementChild !== s) document.head.appendChild(s);
      return;
    }
    s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      /* Hide custom Inbounds/Clients overview from ms 0 while native page "در حال بارگذاری..." spinner is active */
      main:has(.ant-spin-spinning.ant-spin-show-text) :is(.op-v78-overview-root, .op-v79-overview-root, .op-v81-overview-root),
      main:has(.ant-spin-spinning .ant-spin-text) :is(.op-v78-overview-root, .op-v79-overview-root, .op-v81-overview-root),
      main:has(.ant-spin-lg.ant-spin-spinning) :is(.op-v78-overview-root, .op-v79-overview-root, .op-v81-overview-root),
      main:has(.ant-spin-nested-loading > div > .ant-spin-spinning) :is(.op-v78-overview-root, .op-v79-overview-root, .op-v81-overview-root),
      main:has(.ant-spin-container.ant-spin-blur) :is(.op-v78-overview-root, .op-v79-overview-root, .op-v81-overview-root),
      .ant-layout-content:has(.ant-spin-spinning.ant-spin-show-text) :is(.op-v78-overview-root, .op-v79-overview-root, .op-v81-overview-root),
      .ant-layout-content:has(.ant-spin-lg.ant-spin-spinning) :is(.op-v78-overview-root, .op-v79-overview-root, .op-v81-overview-root) {
        display: none !important;
      }

      /* Pure CSS fallback: hide any injected overview block holding the custom search input or .op-acc-tbl while page spinner is visible */
      main:has(.ant-spin-spinning.ant-spin-show-text) > div:has(input[placeholder*="اینباند"]):not(:has(.ant-spin-spinning)),
      main:has(.ant-spin-spinning.ant-spin-show-text) > div:has(input[placeholder*="inbound" i]):not(:has(.ant-spin-spinning)),
      main:has(.ant-spin-lg.ant-spin-spinning) > div:has(input[placeholder*="اینباند"]):not(:has(.ant-spin-spinning)),
      main:has(.ant-spin-lg.ant-spin-spinning) > div:has(input[placeholder*="inbound" i]):not(:has(.ant-spin-spinning)),
      main:has(.ant-spin-spinning.ant-spin-show-text) > div:has(.op-acc-tbl):not(:has(.ant-spin-spinning)),
      main:has(.ant-spin-lg.ant-spin-spinning) > div:has(.op-acc-tbl):not(:has(.ant-spin-spinning)) {
        display: none !important;
      }
    `;
    document.head.appendChild(s);
  }

  // Instant tagger for custom overview root as soon as overpanel-brand injects it into <main>
  function tagCustomOverviewFast() {
    if (!/\/(inbounds|clients)(\/|$)/i.test(window.location.pathname || "")) return;
    const main = document.querySelector("main, .ant-layout-content");
    if (!main) return;
    const anchor = Array.from(main.querySelectorAll("input")).find((inp) =>
      /اینباند.*کلاینت|search\s+inbound|client\s+or\s+note|کلاینت یا توضیحات/i.test(inp.getAttribute("placeholder") || "")
    );
    if (!anchor) return;
    let cur = anchor.parentElement;
    while (cur && cur.parentElement && cur.parentElement !== main) {
      if (cur.parentElement.querySelector(".ant-spin-spinning, .ant-spin-nested-loading, .ant-table-wrapper")) break;
      cur = cur.parentElement;
    }
    if (cur && cur !== main && !cur.querySelector(".ant-spin-spinning")) {
      cur.classList.add("op-v81-overview-root");
    }
  }

  let mainObs = null;
  function bindMainObserver() {
    const main = document.querySelector("main, .ant-layout-content");
    if (!main || main.dataset.opV81Obs === "1") return;
    main.dataset.opV81Obs = "1";
    if (mainObs) { try { mainObs.disconnect(); } catch (_) {} }
    mainObs = new MutationObserver(() => { tagCustomOverviewFast(); });
    mainObs.observe(main, { childList: true, subtree: false });
  }

  function runV81() {
    injectV81Style();
    bindMainObserver();
    tagCustomOverviewFast();
  }

  const pPush = history.pushState;
  history.pushState = function () {
    const r = pPush.apply(this, arguments);
    runV81();
    setTimeout(runV81, 60);
    setTimeout(runV81, 260);
    return r;
  };
  window.addEventListener("popstate", () => { runV81(); setTimeout(runV81, 120); });
  window.addEventListener("load", () => { runV81(); setTimeout(runV81, 300); });
  runV81();
})();
/* === OP_V81_STABILITY_END === */
/* === OP_V82_RELEASE_POLISH_START === */
(function () {
  if (window.__OP_V82_RELEASE_POLISH__) return;
  window.__OP_V82_RELEASE_POLISH__ = true;

  const STYLE_ID = "ov-v82-release-polish-style";

  function injectV82Style() {
    let s = document.getElementById(STYLE_ID);
    if (s) {
      if (document.head.lastElementChild !== s) document.head.appendChild(s);
      return;
    }
    s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      /* Clean native-compatible mobile modal scroll (ZERO color/tab overrides!) */
      @media (max-width: 768px) {
        html body .ant-modal {
          width: calc(100vw - 14px) !important;
          max-width: calc(100vw - 14px) !important;
          margin: 0 auto !important;
          top: 8px !important;
          padding-bottom: 16px !important;
        }
        html body .ant-modal .ant-modal-content {
          max-height: calc(100dvh - 20px) !important;
          display: flex !important;
          flex-direction: column !important;
          overflow: hidden !important;
        }
        html body .ant-modal .ant-modal-header,
        html body .ant-modal .ant-modal-footer {
          flex: 0 0 auto !important;
        }
        html body .ant-modal .ant-modal-body {
          flex: 1 1 auto !important;
          min-height: 0 !important;
          overflow-y: auto !important;
          overflow-x: hidden !important;
          -webkit-overflow-scrolling: touch !important;
          touch-action: pan-y !important;
          overscroll-behavior: contain !important;
        }
      }

      /* Prevent any orphaned native dropdown from staying stuck above an open modal */
      body.op-v82-modal-active .ant-dropdown:not(.ant-dropdown-hidden),
      body.op-v82-modal-active [data-radix-popper-content-wrapper]:has([role="menu"]) {
        opacity: 0 !important;
        pointer-events: none !important;
        visibility: hidden !important;
      }
    `;
    document.head.appendChild(s);
  }

  function isDialogOpenNow() {
    const modals = document.querySelectorAll(".ant-modal-wrap, .ant-drawer-open, [role='dialog']");
    for (const el of modals) {
      if (el.closest(".op-m22-drawer")) continue;
      const st = getComputedStyle(el);
      if (st.display === "none" || st.visibility === "hidden" || parseFloat(st.opacity || "1") === 0) continue;
      const r = el.getBoundingClientRect();
      if (r.width > 160 && r.height > 100) return true;
    }
    return false;
  }

  function syncModalBodyState() {
    const open = isDialogOpenNow(); if (open) window.__opV83SawDialog = true;
    document.body.classList.toggle("op-v82-modal-active", open);
    if (open && document.body.classList.contains("op-silent-native-menu")) {
      document.body.classList.remove("op-silent-native-menu");
    }
  }

  // Trigger React click safely (even if element is off-screen or uses synthetic React props)
  function triggerClickSmart(el) {
    if (!el) return false;
    try {
      const propKey = Object.keys(el).find((k) => k.startsWith("__reactProps$"));
      if (propKey && el[propKey] && typeof el[propKey].onClick === "function") {
        el.click();
        return true;
      }
    } catch (_) {}
    try {
      el.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, cancelable: true, button: 0 }));
      el.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0 }));
      el.dispatchEvent(new MouseEvent("mouseup", { bubbles: true, cancelable: true, button: 0 }));
      el.click();
      return true;
    } catch (_) {
      try { el.click(); return true; } catch (__) { return false; }
    }
  }

  function findCustomCardHost(btn) {
    let cur = btn && btn.parentElement;
    for (let i = 0; i < 7 && cur && cur !== document.body; i++) {
      const txt = cur.textContent || "";
      if (/(Port|پورت)\s*:\s*\d{2,5}/i.test(txt) && /\b(VLESS|VMess|Trojan|Shadowsocks|Hysteria|TUIC|WireGuard|SOCKS|HTTP)\b/i.test(txt)) {
        return cur;
      }
      cur = cur.parentElement;
    }
    return null;
  }

  // Locate the native toolbar "+" / "Add Client" button on /clients (ALL languages, Desktop + Mobile!)
  function findNativeClientsAddBtn() {
    const main = document.querySelector("main, .ant-layout-content");
    if (!main) return null;
    const overview = main.querySelector(".op-v79-overview-root, .op-v78-overview-root, .op-v81-overview-root");
    const btns = Array.from(main.querySelectorAll("button"));

    // Pass 1: Explicit "+" / anticon-plus / lucide-plus button outside the custom overview cards
    let hit = btns.find((b) => {
      if (b.closest(".ant-modal, .ant-drawer, #op-ar-widget")) return false;
      if (overview && overview.contains(b)) return false;
      if (findCustomCardHost(b)) return false;
      const t = (b.textContent || "").replace(/\s+/g, " ").trim();
      const cls = (b.className || "") + " " + (b.getAttribute("aria-label") || "") + " " + (b.getAttribute("title") || "");
      const html = b.innerHTML || "";
      if (t === "+") return true;
      if (b.querySelector(".anticon-plus, .lucide-plus, svg[class*='plus']")) return true;
      if (/add|create|new|افزودن|جدید|добавить|إضافة|ekle|添加/i.test(cls)) return true;
      if (/<svg/i.test(html) && (/M12\s*5v14|M5\s*12h14|M482\s*152|M12\s*4\.5v15|x1="12"[^>]*y1="5"|d="M12 5v14"|d="M5 12h14"/i.test(html))) return true;
      return false;
    });
    if (hit) return hit;

    // Pass 2: Primary button inside the top native card toolbar (first .ant-btn-primary outside overview)
    hit = btns.find((b) => {
      if (b.closest(".ant-modal, .ant-drawer, #op-ar-widget, table")) return false;
      if (overview && overview.contains(b)) return false;
      if (findCustomCardHost(b)) return false;
      return b.classList.contains("ant-btn-primary");
    });
    return hit || null;
  }

  // Locate native inbound row's ⋮ more button (works even inside off-screen .op-v79-sr-hidden rows!)
  function findNativeMoreBtnForInbound(remark, portStr) {
    const main = document.querySelector("main, .ant-layout-content");
    if (!main) return null;
    const overview = main.querySelector(".op-v79-overview-root, .op-v78-overview-root, .op-v81-overview-root");

    const moreBtns = Array.from(main.querySelectorAll("button")).filter((b) => {
      if (b.closest(".ant-modal, .ant-drawer, #op-ar-widget")) return false;
      if (overview && overview.contains(b)) return false;
      if (findCustomCardHost(b)) return false;
      const cls = (b.className || "") + " " + (b.getAttribute("aria-label") || "") + " " + (b.getAttribute("title") || "");
      const html = b.innerHTML || "";
      return /more|ellipsis|dropdown|menu/i.test(cls) ||
        b.getAttribute("aria-haspopup") === "menu" ||
        !!b.querySelector(".anticon-more, .anticon-ellipsis, .lucide-more-vertical, .lucide-ellipsis-vertical, .lucide-more-horizontal") ||
        (html.includes("<circle") && (html.match(/<circle/g) || []).length >= 3) ||
        /⋮|⋯|\.\.\./.test((b.textContent || "").trim());
    });
    if (!moreBtns.length) return null;
    if (moreBtns.length === 1) return moreBtns[0];

    for (const mb of moreBtns) {
      let row = mb.parentElement;
      for (let i = 0; i < 6 && row && row !== main; i++) {
        const rt = row.textContent || "";
        if (remark && rt.includes(remark)) return mb;
        if (portStr && rt.includes(portStr)) return mb;
        row = row.parentElement;
      }
    }
    return moreBtns[0];
  }

  const ADD_CLIENT_RE = /^(\+?\s*)?(کلاینت جدید|افزودن کلاینت|کاربر جدید|Add Client|New Client|Добавить клиента|إضافة عميل|Müşteri Ekle|添加用户|添加客户端)(\s*\+)?$/i;
  const EDIT_MENU_RE = /(edit|ویرایش|تغییر|编辑|редактир|düzenle|수정|تعديل|bearbeiten|editar|chỉnh sửa)/i;
  const CLIENT_WORD_RE = /(client|کلاینت|کاربر|用户|клиент|عميل|müşteri)/i;

  function isPencilButton(btn) {
    const meta = ((btn.getAttribute("title") || "") + " " + (btn.getAttribute("aria-label") || "") + " " + (btn.className || "")).toLowerCase();
    if (/edit|pencil|ویرایش/.test(meta)) return true;
    const svg = btn.querySelector("svg");
    if (!svg) return false;
    const sc = (svg.getAttribute("class") || "").toLowerCase();
    if (/pencil|edit|pen/.test(sc)) return true;
    return /21\.174|18\.5\s*2\.5|17\s*3a2|11\s*4H4|16\.862|M3\s*17\.25|M15\.232|M12\s*20h9/i.test(svg.innerHTML || "");
  }

  function clickOpenEditMenuItem() {
    const items = Array.from(document.querySelectorAll(
      '[role="menuitem"], [data-slot="dropdown-menu-item"], .ant-dropdown:not(.ant-dropdown-hidden) .ant-dropdown-menu-item, [data-radix-popper-content-wrapper] button'
    )).filter((el) => !el.closest(".op-inb-pop-menu") && !el.classList.contains("op-injected-edit-item"));

    const visible = items.filter((el) => {
      const r = el.getBoundingClientRect();
      return r.width > 12 && r.height > 8;
    });

    let hit = visible.find((el) => {
      const t = (el.textContent || "").trim();
      return EDIT_MENU_RE.test(t) && !CLIENT_WORD_RE.test(t);
    });
    if (!hit) {
      hit = visible.find((el) => (el.querySelector(".anticon-edit, .lucide-pencil, .lucide-edit") || isPencilButton(el)) && !CLIENT_WORD_RE.test(el.textContent || ""));
    }
    if (hit) {
      triggerClickSmart(hit);
      return true;
    }
    return false;
  }

  let addClientGuardTimer = null;
  let editFallbackTimer = null;

  // Non-competing bubble-phase fallback listener (Desktop + Mobile):
  // Lets native overpanel-brand.js run FIRST; ONLY intervenes if no modal opened!
  document.addEventListener("click", (ev) => {
    const btn = ev.target && ev.target.closest && ev.target.closest("button");
    if (!btn || btn.closest(".ant-modal, .ant-drawer, .ant-dropdown, #op-m22-topbar")) {
      setTimeout(syncModalBodyState, 60);
      setTimeout(syncModalBodyState, 240);
      return;
    }

    const cardHost = findCustomCardHost(btn);
    if (!cardHost) {
      setTimeout(syncModalBodyState, 80);
      return;
    }

    const txt = (btn.textContent || "").replace(/\s+/g, " ").trim();

    // A) "+ کلاینت جدید" / "+ Add Client" fallback (Desktop + Mobile, even after QR modal closes!)
    if (ADD_CLIENT_RE.test(txt)) {
      if (addClientGuardTimer) clearTimeout(addClientGuardTimer);
      addClientGuardTimer = setTimeout(() => {
        addClientGuardTimer = null;
        if (isDialogOpenNow()) return;
        const nativeAdd = findNativeClientsAddBtn();
        if (nativeAdd) triggerClickSmart(nativeAdd);
      }, 260);
      return;
    }

    // B) Edit Inbound Pencil fallback (v83: STRICTLY MOBILE <=768px ONLY, zero double-trigger on Desktop!)
    if (window.innerWidth <= 768 && isPencilButton(btn) && /\/inbounds(\/|$)/i.test(window.location.pathname || "")) {
      const cardTxt = cardHost.textContent || "";
      const pm = cardTxt.match(/(?:Port|پورت)\s*:\s*(\d{2,5})/i);
      const portStr = pm ? pm[1] : "";
      let remark = "";
      for (const el of cardHost.querySelectorAll("h1, h2, h3, h4, strong, b, span, div")) {
        const s = (el.textContent || "").trim();
        if (el.children.length === 0 && s.length >= 2 && s.length <= 48 &&
            !/^(VLESS|VMess|Trojan|Shadowsocks|Port|پورت|All:|Live:|0 B|\d+|Reality|TCP|WS|gRPC|TLS)/i.test(s)) {
          remark = s;
          break;
        }
      }
      if (editFallbackTimer) clearTimeout(editFallbackTimer);
      window.__opV83SawDialog = false;
      editFallbackTimer = setTimeout(() => {
        editFallbackTimer = null;
        if (window.__opV83SawDialog || isDialogOpenNow()) { syncModalBodyState(); return; }
        const moreBtn = findNativeMoreBtnForInbound(remark, portStr);
        if (!moreBtn) return;
        document.body.classList.add("op-silent-native-menu");
        triggerClickSmart(moreBtn);
        let tries = 0;
        const poll = () => {
          tries++;
          if (window.__opV83SawDialog || isDialogOpenNow()) {
            document.body.classList.remove("op-silent-native-menu");
            return;
          }
          if (clickOpenEditMenuItem()) {
            setTimeout(() => { document.body.classList.remove("op-silent-native-menu"); syncModalBodyState(); }, 220);
            return;
          }
          if (tries < 8) setTimeout(poll, 65);
          else document.body.classList.remove("op-silent-native-menu");
        };
        setTimeout(poll, 55);
      }, 1350);
    }
  }, false);

  // Clean up modal/dropdown body state on portal changes (0% idle CPU, direct body children only)
  if (document.body) {
    const portalObs = new MutationObserver(() => {
      syncModalBodyState();
      setTimeout(syncModalBodyState, 120);
    });
    portalObs.observe(document.body, { childList: true, subtree: false });
  }

  injectV82Style();
  syncModalBodyState();
})();
/* === OP_V82_RELEASE_POLISH_END === */
/* === OP_V83_FIX_START === */
(function () {
  if (window.__OP_V83_FIX__) return;
  window.__OP_V83_FIX__ = true;

  const STYLE_ID = "ov-v83-reseller-nav-fix-style";

  function injectV83Style() {
    let s = document.getElementById(STYLE_ID);
    if (s) {
      if (document.head.lastElementChild !== s) document.head.appendChild(s);
      return;
    }
    s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      /* =====================================================================
         RESELLERS ("نمایندگان") SIDEBAR ITEM — IDENTICAL TO NATIVE MENU ITEMS
         - Inactive: transparent bg, zero border, muted gray text & icon (NO gold!)
         - Hover: subtle translucent highlight, white text (exact AntD menu match)
         - Active (.op-v83-res-active ONLY on /resellers): active theme accent!
         ===================================================================== */
      html body aside.ant-layout-sider .op-below-routing-wrap .op-sider-resellers-nav,
      html body aside.ant-layout-sider .op-sider-resellers-nav,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav.active,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav.is-active,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav.op-v38-nav-active,
      html body .ant-drawer.op-m22-drawer .op-sider-resellers-nav {
        background: transparent !important;
        background-color: transparent !important;
        background-image: none !important;
        border: 1px solid transparent !important;
        box-shadow: none !important;
        color: rgba(255, 255, 255, 0.68) !important;
        font-weight: 400 !important;
        border-radius: 10px !important;
      }

      /* Strip gold color/box from inner icon & label spans when inactive */
      html body aside.ant-layout-sider .op-below-routing-wrap .op-sider-resellers-nav .op-v38-ico-box,
      html body aside.ant-layout-sider .op-sider-resellers-nav .op-v38-ico-box,
      html body aside.ant-layout-sider .op-sider-resellers-nav > span,
      html body .ant-drawer.op-m22-drawer .op-sider-resellers-nav > span {
        background: transparent !important;
        background-image: none !important;
        border-color: transparent !important;
        box-shadow: none !important;
        color: inherit !important;
      }
      html body aside.ant-layout-sider .op-sider-resellers-nav svg,
      html body .ant-drawer.op-m22-drawer .op-sider-resellers-nav svg {
        color: inherit !important;
        stroke: currentColor !important;
        opacity: 0.78 !important;
      }

      /* Hover state (matches native menu items like مسیریابی & خروجی‌ها) */
      html body aside.ant-layout-sider .op-below-routing-wrap .op-sider-resellers-nav:hover,
      html body aside.ant-layout-sider .op-sider-resellers-nav:hover,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav:hover,
      html body .ant-drawer.op-m22-drawer .op-sider-resellers-nav:hover {
        background: rgba(255, 255, 255, 0.06) !important;
        background-image: none !important;
        border-color: transparent !important;
        color: #ffffff !important;
      }
      html body aside.ant-layout-sider .op-sider-resellers-nav:hover svg {
        opacity: 1 !important;
      }

      /* Active state: ONLY when actually on /panel/resellers (follows current theme accent!) */
      html body aside.ant-layout-sider .op-below-routing-wrap .op-sider-resellers-nav.op-v83-res-active,
      html body aside.ant-layout-sider .op-sider-resellers-nav.op-v83-res-active,
      html body aside.ant-layout-sider:not(.ant-layout-sider-collapsed):not(.op-is-collapsed) .op-below-routing-wrap .op-sider-resellers-nav.op-v83-res-active,
      html body .ant-drawer.op-m22-drawer .op-sider-resellers-nav.op-v83-res-active {
        background: var(--op-accent-soft, rgba(255, 255, 255, 0.10)) !important;
        background-image: none !important;
        border: 1px solid rgba(255, 255, 255, 0.14) !important;
        color: var(--op-accent, #ffffff) !important;
        font-weight: 600 !important;
      }
      html body aside.ant-layout-sider .op-sider-resellers-nav.op-v83-res-active svg,
      html body .ant-drawer.op-m22-drawer .op-sider-resellers-nav.op-v83-res-active svg {
        color: var(--op-accent, #ffffff) !important;
        opacity: 1 !important;
      }
    `;
    document.head.appendChild(s);
  }

  function syncResellersNavState() {
    injectV83Style();
    const onResellers = /\/resellers?(\/|$)/i.test(window.location.pathname || "");
    document.querySelectorAll(".op-sider-resellers-nav").forEach((el) => {
      el.classList.toggle("op-v83-res-active", onResellers);
      if (!onResellers) {
        el.classList.remove("active", "is-active", "op-v38-nav-active", "ant-menu-item-selected");
        el.style.removeProperty("background");
        el.style.removeProperty("background-color");
        el.style.removeProperty("border");
        el.style.removeProperty("border-color");
        el.style.removeProperty("color");
      }
    });
  }

  const pPush = history.pushState;
  history.pushState = function () {
    const r = pPush.apply(this, arguments);
    syncResellersNavState();
    setTimeout(syncResellersNavState, 120);
    setTimeout(syncResellersNavState, 400);
    return r;
  };
  window.addEventListener("popstate", () => {
    syncResellersNavState();
    setTimeout(syncResellersNavState, 150);
  });
  window.addEventListener("load", () => {
    syncResellersNavState();
    setTimeout(syncResellersNavState, 350);
  });
  document.addEventListener("click", () => {
    setTimeout(syncResellersNavState, 40);
    setTimeout(syncResellersNavState, 220);
  }, true);

  syncResellersNavState();
  setTimeout(syncResellersNavState, 300);
})();
/* === OP_V83_FIX_END === */
/* === OP_V86_RESELLER_CSS_START === */
(function () {
  if (window.__OP_V86_RESELLER_CSS__) return;
  window.__OP_V86_RESELLER_CSS__ = true;
  const ID = "ov-v86-reseller-clean-css";
  function mountCss() {
    let s = document.getElementById(ID);
    if (!s) {
      s = document.createElement("style");
      s.id = ID;
      s.textContent = `
        /* Exact match to overpanel-brand.css + html[data-op-theme] specificity, ZERO yellow border when inactive! */
        html[data-op-theme] body aside.ant-layout-sider .op-sider-resellers-nav:not(.op-v83-res-active),
        html body aside.ant-layout-sider .op-sider-resellers-nav:not(.op-v83-res-active),
        html[data-op-theme] body aside.ant-layout-sider .op-below-routing-wrap .op-sider-resellers-nav:not(.op-v83-res-active),
        html body .ant-drawer .op-sider-resellers-nav:not(.op-v83-res-active) {
          background: transparent !important;
          background-image: none !important;
          border: 1px solid transparent !important;
          border-color: transparent !important;
          box-shadow: none !important;
          color: rgba(255, 255, 255, 0.70) !important;
          font-weight: 400 !important;
          transform: none !important;
        }
        html[data-op-theme] body aside.ant-layout-sider .op-sider-resellers-nav:not(.op-v83-res-active):hover,
        html body aside.ant-layout-sider .op-sider-resellers-nav:not(.op-v83-res-active):hover,
        html body .ant-drawer .op-sider-resellers-nav:not(.op-v83-res-active):hover {
          background: rgba(255, 255, 255, 0.06) !important;
          background-image: none !important;
          border-color: transparent !important;
          box-shadow: none !important;
          color: #ffffff !important;
          transform: none !important;
        }
        /* Kill yellow border & tinted background on inner icon box & badge from overpanel-brand.css */
        html[data-op-theme] body .op-sider-resellers-nav:not(.op-v83-res-active) .op-sider-resellers-ico,
        html body .op-sider-resellers-nav:not(.op-v83-res-active) .op-sider-resellers-ico,
        html[data-op-theme] body .op-sider-resellers-nav:not(.op-v83-res-active) .op-v38-ico-box,
        html body .op-sider-resellers-nav:not(.op-v83-res-active) .op-v38-ico-box {
          background: transparent !important;
          background-image: none !important;
          border: none !important;
          border-color: transparent !important;
          box-shadow: none !important;
          color: inherit !important;
        }
        html[data-op-theme] body .op-sider-resellers-nav:not(.op-v83-res-active) .op-sider-resellers-badge,
        html body .op-sider-resellers-nav:not(.op-v83-res-active) .op-sider-resellers-badge {
          background: rgba(255, 255, 255, 0.08) !important;
          border: 1px solid rgba(255, 255, 255, 0.14) !important;
          color: rgba(255, 255, 255, 0.72) !important;
        }
      `;
    }
    if (document.head && document.head.lastElementChild !== s) {
      document.head.appendChild(s);
    }
  }
  mountCss();
  window.addEventListener("load", () => { mountCss(); setTimeout(mountCss, 600); });
})();
/* === OP_V86_RESELLER_CSS_END === */
/* === OP_V87_DEEP_OPT_START === */
(function () {
  if (window.__OP_V87_DEEP_OPT__) return;
  window.__OP_V87_DEEP_OPT__ = true;

  const STYLE_ID = "ov-v87-reseller-and-perf-style";

  function ensureV87Style() {
    let s = document.getElementById(STYLE_ID);
    if (!s) {
      s = document.createElement("style");
      s.id = STYLE_ID;
      s.textContent = `
        /* 100% Native Resellers Sidebar Item (ZERO yellow border/box/focus/hover glow across ALL themes!) */
        html[data-op-theme] body aside.ant-layout-sider .op-sider-resellers-nav,
        html body aside.ant-layout-sider .op-sider-resellers-nav,
        html[data-op-theme] body aside.ant-layout-sider .op-sider-resellers-nav:focus,
        html[data-op-theme] body aside.ant-layout-sider .op-sider-resellers-nav:focus-visible,
        html[data-op-theme] body aside.ant-layout-sider .op-below-routing-wrap .op-sider-resellers-nav,
        html body .ant-drawer .op-sider-resellers-nav {
          background: transparent !important;
          background-color: transparent !important;
          background-image: none !important;
          border: 1px solid transparent !important;
          border-color: transparent !important;
          outline: none !important;
          box-shadow: none !important;
          color: rgba(255, 255, 255, 0.68) !important;
          font-weight: 400 !important;
          transform: none !important;
        }
        html[data-op-theme] body aside.ant-layout-sider .op-sider-resellers-nav:hover,
        html body aside.ant-layout-sider .op-sider-resellers-nav:hover,
        html body .ant-drawer .op-sider-resellers-nav:hover {
          background: rgba(255, 255, 255, 0.06) !important;
          background-image: none !important;
          border-color: transparent !important;
          box-shadow: none !important;
          color: #ffffff !important;
          transform: none !important;
        }
        /* Active state uses crisp native subtle slate/blue tint — NEVER garish yellow box! */
        html[data-op-theme] body aside.ant-layout-sider .op-sider-resellers-nav.op-v83-res-active,
        html body aside.ant-layout-sider .op-sider-resellers-nav.op-v83-res-active,
        html body .ant-drawer .op-sider-resellers-nav.op-v83-res-active {
          background: rgba(56, 189, 248, 0.14) !important;
          background-image: none !important;
          border: 1px solid rgba(56, 189, 248, 0.28) !important;
          color: #7dd3fc !important;
          font-weight: 600 !important;
          box-shadow: none !important;
        }
        /* Strip yellow box from inner icon & badge in ALL states */
        html[data-op-theme] body .op-sider-resellers-nav .op-sider-resellers-ico,
        html body .op-sider-resellers-nav .op-sider-resellers-ico,
        html[data-op-theme] body .op-sider-resellers-nav .op-v38-ico-box,
        html body .op-sider-resellers-nav .op-v38-ico-box {
          background: transparent !important;
          background-image: none !important;
          border: none !important;
          border-color: transparent !important;
          box-shadow: none !important;
          color: inherit !important;
        }
        html[data-op-theme] body .op-sider-resellers-nav .op-sider-resellers-badge,
        html body .op-sider-resellers-nav .op-sider-resellers-badge {
          background: rgba(255, 255, 255, 0.08) !important;
          border: 1px solid rgba(255, 255, 255, 0.14) !important;
          color: rgba(255, 255, 255, 0.72) !important;
        }
      `;
    }
    // Always keep at tail of <head> so overpanel-brand.css injected later cannot win
    if (document.head && document.head.lastElementChild !== s) {
      document.head.appendChild(s);
    }
  }

  ensureV87Style();
  window.addEventListener("load", () => { ensureV87Style(); setTimeout(ensureV87Style, 700); });
  window.addEventListener("popstate", ensureV87Style);
})();
/* === OP_V87_DEEP_OPT_END === */
/* === OP_V88_TUNNEL_GUARD_PRO_START === */
(function () {
  if (window.__OP_V88_TUNNEL_GUARD_PRO__) return;
  window.__OP_V88_TUNNEL_GUARD_PRO__ = true;

  const STYLE_ID = "ov-v88-tunnel-guard-style";
  let cachedCsrf = "";
  let modalRefreshTimer = null;
  let state = {
    data: null,
    tab: "sessions", // sessions | settings | proxy | logs
    filter: "all",   // all | online | tunneled | exceeded | paused
    query: "",
    autoRefresh: false,
    busy: false
  };

  function isFa() {
    return /[\u0600-\u06FF]/.test((document.body && document.body.innerText || "").slice(0, 600));
  }

  function getBaseNoSlash() {
    if (window.OP_BASE_PATH && typeof window.OP_BASE_PATH === "string") {
      const clean = "/" + window.OP_BASE_PATH.replace(/^\/+|\/+$/g, "");
      return clean === "/" ? "" : clean;
    }
    const p = window.location.pathname || "/";
    const idx = p.indexOf("/panel");
    if (idx > 0) return p.slice(0, idx).replace(/\/+$/, "");
    return "";
  }

  async function getCsrf(force) {
    if (cachedCsrf && !force) return cachedCsrf;
    try {
      const r = await fetch(getBaseNoSlash() + "/csrf-token", { credentials: "same-origin" });
      if (r.ok) {
        const j = await r.json();
        if (j && j.success && typeof j.obj === "string") {
          cachedCsrf = j.obj;
          return cachedCsrf;
        }
      }
    } catch (_) {}
    return "";
  }

  async function apiCall(endpoint, bodyObj) {
    const base = getBaseNoSlash();
    const method = bodyObj !== undefined ? "POST" : "GET";
    for (let attempt = 0; attempt < 2; attempt++) {
      const hdrs = { Accept: "application/json" };
      if (method === "POST") {
        hdrs["Content-Type"] = "application/json";
        const csrf = await getCsrf(attempt > 0);
        if (csrf) hdrs["X-CSRF-Token"] = csrf;
      }
      try {
        const r = await fetch(base + "/iplimit-api/" + endpoint, {
          method,
          credentials: "same-origin",
          headers: hdrs,
          body: method === "POST" ? JSON.stringify(bodyObj) : undefined
        });
        if (r.status === 403 && method === "POST" && attempt === 0) continue;
        return r.ok ? await r.json() : { ok: false, error: "HTTP " + r.status };
      } catch (e) {
        return { ok: false, error: String(e) };
      }
    }
    return { ok: false, error: "Request failed" };
  }

  function esc(s) {
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function fmtRelTime(tsSec, fa) {
    if (!tsSec) return "—";
    const diff = Math.max(0, Math.floor(Date.now() / 1000) - Number(tsSec));
    if (diff < 60) return fa ? `${diff} ثانیه پیش` : `${diff}s ago`;
    if (diff < 3600) return fa ? `${Math.floor(diff / 60)} دقیقه پیش` : `${Math.floor(diff / 60)}m ago`;
    if (diff < 86400) return fa ? `${Math.floor(diff / 3600)} ساعت پیش` : `${Math.floor(diff / 3600)}h ago`;
    return fa ? `${Math.floor(diff / 86400)} روز پیش` : `${Math.floor(diff / 86400)}d ago`;
  }

  function fmtRemain(untilSec, fa) {
    const rem = Math.max(0, Number(untilSec) - Math.floor(Date.now() / 1000));
    if (rem <= 0) return "";
    const m = Math.floor(rem / 60), s = rem % 60;
    return fa ? `${m}د ${s}ث` : `${m}m ${s}s`;
  }

  function showToast(msg, isErr) {
    let t = document.getElementById("op-v88-toast");
    if (!t) {
      t = document.createElement("div");
      t.id = "op-v88-toast";
      document.body.appendChild(t);
    }
    t.textContent = msg;
    t.className = "op-v88-toast is-show" + (isErr ? " is-err" : "");
    clearTimeout(t._tm);
    t._tm = setTimeout(() => t.classList.remove("is-show"), 3200);
  }

  function injectStyle() {
    if (document.getElementById(STYLE_ID)) return;
    const s = document.createElement("style");
    s.id = STYLE_ID;
    s.textContent = `
      #op-v88-iplim-backdrop {
        position: fixed !important; inset: 0 !important; z-index: 99990 !important;
        background: rgba(3, 7, 18, 0.78) !important; backdrop-filter: blur(8px) !important;
        display: none; align-items: center; justify-content: center; padding: 14px; box-sizing: border-box;
      }
      #op-v88-iplim-backdrop.is-open { display: flex !important; }
      .op-tg-shell {
        width: 100%; max-width: 1060px; max-height: calc(100dvh - 28px);
        background: radial-gradient(circle at 12% 0%, rgba(56, 189, 248, 0.14), transparent 44%),
                    radial-gradient(circle at 88% 0%, rgba(16, 185, 129, 0.12), transparent 42%),
                    linear-gradient(180deg, #0f172a 0%, #090e1a 100%);
        border: 1px solid rgba(56, 189, 248, 0.28); border-radius: 20px;
        box-shadow: 0 24px 64px rgba(0, 0, 0, 0.65); color: #e2e8f0;
        display: flex; flex-direction: column; overflow: hidden; box-sizing: border-box;
      }
      .op-tg-head {
        display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
        padding: 15px 18px; border-bottom: 1px solid rgba(148, 163, 184, 0.16);
        background: rgba(15, 23, 42, 0.72); flex-shrink: 0;
      }
      .op-tg-brand { display: flex; align-items: center; gap: 12px; min-width: 0; }
      .op-tg-ico {
        width: 42px; height: 42px; border-radius: 13px; flex-shrink: 0;
        background: linear-gradient(135deg, rgba(16, 185, 129, 0.22), rgba(56, 189, 248, 0.24));
        border: 1px solid rgba(56, 189, 248, 0.42); display: inline-flex; align-items: center; justify-content: center;
        font-size: 20px;
      }
      .op-tg-title { font-size: 16px; font-weight: 800; color: #f8fafc; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
      .op-tg-ver {
        direction: ltr; font-size: 10.5px; font-weight: 800; padding: 2px 8px; border-radius: 999px;
        background: rgba(16, 185, 129, 0.16); border: 1px solid rgba(16, 185, 129, 0.44); color: #6ee7b7;
      }
      .op-tg-sub { font-size: 11.8px; color: #94a3b8; margin-top: 2px; }
      .op-tg-head-acts { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; }
      .op-tg-btn {
        display: inline-flex; align-items: center; justify-content: center; gap: 6px;
        height: 33px; padding: 0 12px; border-radius: 10px; font-size: 12px; font-weight: 700;
        cursor: pointer; border: 1px solid rgba(148, 163, 184, 0.25); background: rgba(30, 41, 59, 0.78);
        color: #f1f5f9; transition: all 0.15s ease; white-space: nowrap;
      }
      .op-tg-btn:hover { border-color: rgba(56, 189, 248, 0.6); background: rgba(56, 189, 248, 0.18); }
      .op-tg-btn.pri { background: linear-gradient(135deg, #0284c7, #2563eb); border-color: #38bdf8; color: #fff; }
      .op-tg-btn.ok  { background: rgba(16, 185, 129, 0.18); border-color: rgba(16, 185, 129, 0.48); color: #6ee7b7; }
      .op-tg-btn.warn { background: rgba(245, 158, 11, 0.16); border-color: rgba(245, 158, 11, 0.45); color: #fcd34d; }
      .op-tg-btn.err { background: rgba(244, 63, 94, 0.16); border-color: rgba(244, 63, 94, 0.45); color: #fda4af; }
      .op-tg-btn.sm  { height: 27px; padding: 0 9px; font-size: 11px; border-radius: 8px; }
      .op-tg-close {
        width: 33px; height: 33px; border-radius: 10px; border: 1px solid rgba(148, 163, 184, 0.24);
        background: rgba(255, 255, 255, 0.06); color: #e2e8f0; font-size: 18px; cursor: pointer;
        display: inline-flex; align-items: center; justify-content: center;
      }
      .op-tg-close:hover { background: rgba(244, 63, 94, 0.24); border-color: rgba(244, 63, 94, 0.5); color: #fff; }

      .op-tg-body {
        flex: 1 1 auto; min-height: 0; overflow-y: auto; overflow-x: hidden;
        padding: 14px 18px 18px; display: flex; flex-direction: column; gap: 14px;
        -webkit-overflow-scrolling: touch;
      }
      .op-tg-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 10px; }
      .op-tg-kpi {
        padding: 11px 13px; border-radius: 13px; background: rgba(15, 23, 42, 0.72);
        border: 1px solid rgba(148, 163, 184, 0.16); display: flex; flex-direction: column; gap: 4px;
      }
      .op-tg-kpi-lbl { font-size: 11.2px; color: #94a3b8; }
      .op-tg-kpi-val { font-size: 16.5px; font-weight: 800; color: #f8fafc; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
      .op-tg-kpi-sub { font-size: 10.8px; color: #64748b; direction: ltr; text-align: start; word-break: break-all; }

      .op-tg-alert-banner {
        display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px;
        padding: 11px 14px; border-radius: 12px;
        background: rgba(245, 158, 11, 0.12); border: 1px solid rgba(245, 158, 11, 0.42); color: #fde68a; font-size: 12.2px;
      }

      .op-tg-tabs { display: flex; flex-wrap: wrap; gap: 6px; border-bottom: 1px solid rgba(148, 163, 184, 0.15); padding-bottom: 10px; }
      .op-tg-tab {
        height: 34px; padding: 0 13px; border-radius: 10px; font-size: 12.2px; font-weight: 700;
        border: 1px solid rgba(148, 163, 184, 0.18); background: rgba(15, 23, 42, 0.65);
        color: #cbd5e1; cursor: pointer; display: inline-flex; align-items: center; gap: 6px;
      }
      .op-tg-tab.active {
        background: linear-gradient(135deg, rgba(56, 189, 248, 0.24), rgba(16, 185, 129, 0.16));
        border-color: rgba(56, 189, 248, 0.62); color: #fff;
      }

      .op-tg-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
      .op-tg-inp, .op-tg-sel, .op-tg-ta {
        background: #070c17; color: #f8fafc; border: 1px solid rgba(148, 163, 184, 0.26);
        border-radius: 9px; padding: 7px 11px; font-size: 12.3px; outline: none; box-sizing: border-box;
      }
      .op-tg-inp:focus, .op-tg-sel:focus, .op-tg-ta:focus { border-color: #38bdf8; }
      .op-tg-pills { display: flex; flex-wrap: wrap; gap: 5px; }
      .op-tg-pill {
        height: 29px; padding: 0 10px; border-radius: 8px; font-size: 11.4px; font-weight: 700;
        border: 1px solid rgba(148, 163, 184, 0.2); background: rgba(15, 23, 42, 0.72); color: #cbd5e1; cursor: pointer;
      }
      .op-tg-pill.active { background: rgba(56, 189, 248, 0.22); border-color: rgba(56, 189, 248, 0.65); color: #e0f2fe; }

      .op-tg-tbl-wrap { width: 100%; overflow-x: auto; border-radius: 12px; border: 1px solid rgba(148, 163, 184, 0.15); background: rgba(7, 11, 22, 0.65); }
      .op-tg-tbl { width: 100%; min-width: 720px; border-collapse: collapse; font-size: 12.2px; }
      .op-tg-tbl th {
        padding: 10px 11px; text-align: start; font-size: 11.4px; font-weight: 800; color: #94a3b8;
        background: rgba(15, 23, 42, 0.9); border-bottom: 1px solid rgba(148, 163, 184, 0.16); white-space: nowrap;
      }
      .op-tg-tbl td {
        padding: 9px 11px; border-bottom: 1px solid rgba(148, 163, 184, 0.09); vertical-align: middle; color: #e2e8f0;
      }
      .op-tg-tbl tr:last-child td { border-bottom: none; }
      .op-tg-badge {
        display: inline-flex; align-items: center; gap: 4px; padding: 2px 8px; border-radius: 999px;
        font-size: 10.8px; font-weight: 800; white-space: nowrap;
      }
      .op-tg-badge.green { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; border: 1px solid rgba(16, 185, 129, 0.4); }
      .op-tg-badge.red   { background: rgba(244, 63, 94, 0.18); color: #fda4af; border: 1px solid rgba(244, 63, 94, 0.42); }
      .op-tg-badge.amber { background: rgba(245, 158, 11, 0.18); color: #fcd34d; border: 1px solid rgba(245, 158, 11, 0.42); }
      .op-tg-badge.cyan  { background: rgba(56, 189, 248, 0.18); color: #7dd3fc; border: 1px solid rgba(56, 189, 248, 0.42); }
      .op-tg-badge.gray  { background: rgba(148, 163, 184, 0.14); color: #cbd5e1; border: 1px solid rgba(148, 163, 184, 0.25); }

      .op-tg-grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
      .op-tg-card {
        padding: 13px 14px; border-radius: 13px; background: rgba(15, 23, 42, 0.72);
        border: 1px solid rgba(148, 163, 184, 0.16); display: flex; flex-direction: column; gap: 10px;
      }
      .op-tg-card-title { font-size: 13px; font-weight: 800; color: #f8fafc; border-bottom: 1px solid rgba(148, 163, 184, 0.12); padding-bottom: 7px; }
      .op-tg-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
      .op-tg-lbl { font-size: 12.2px; color: #e2e8f0; font-weight: 600; }
      .op-tg-hint { font-size: 11px; color: #94a3b8; }
      .op-tg-chk { width: 18px; height: 18px; accent-color: #38bdf8; cursor: pointer; }

      .op-v88-toast {
        position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%) translateY(20px);
        z-index: 99999; padding: 9px 16px; border-radius: 11px; font-size: 12.5px; font-weight: 700;
        background: rgba(16, 185, 129, 0.95); color: #052e16; box-shadow: 0 10px 30px rgba(0, 0, 0, 0.45);
        opacity: 0; pointer-events: none; transition: all 0.2s ease;
      }
      .op-v88-toast.is-err { background: rgba(244, 63, 94, 0.95); color: #fff; }
      .op-v88-toast.is-show { opacity: 1; transform: translateX(-50%) translateY(0); }

      @media (max-width: 768px) {
        #op-v88-iplim-backdrop { padding: 6px; }
        .op-tg-shell { border-radius: 15px; max-height: calc(100dvh - 12px); }
        .op-tg-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        .op-tg-grid-2 { grid-template-columns: 1fr; }
        .op-tg-head, .op-tg-body { padding: 11px 12px; }
      }
    `;
    document.head.appendChild(s);
  }

  function closeModal() {
    const bd = document.getElementById("op-v88-iplim-backdrop");
    if (bd) bd.classList.remove("is-open");
    if (modalRefreshTimer) { clearInterval(modalRefreshTimer); modalRefreshTimer = null; }
  }

  function syncAutoRefreshTimer() {
    if (modalRefreshTimer) { clearInterval(modalRefreshTimer); modalRefreshTimer = null; }
    const bd = document.getElementById("op-v88-iplim-backdrop");
    if (state.autoRefresh && bd && bd.classList.contains("is-open")) {
      modalRefreshTimer = setInterval(() => {
        if (document.hidden || state.busy) return;
        if (state.tab === "sessions" || state.tab === "logs") refreshData(true);
      }, 8000);
    }
  }

  async function refreshData(silent) {
    state.busy = true;
    const res = await apiCall("sessions");
    state.busy = false;
    if (res && res.ok) {
      state.data = res;
      renderModal();
    } else if (!silent) {
      showToast((isFa() ? "خطا در دریافت اطلاعات: " : "Fetch error: ") + (res && res.error || "Unknown"), true);
    }
  }

  async function runAdminAction(actionName, extra, okMsg) {
    state.busy = true;
    const res = await apiCall("save-settings", Object.assign({ _action: actionName }, extra || {}));
    state.busy = false;
    if (res && res.ok) {
      state.data = res;
      renderModal();
      if (okMsg) showToast(okMsg, false);
    } else {
      showToast((isFa() ? "خطا: " : "Error: ") + (res && res.error || "Failed"), true);
    }
  }

  function renderModal() {
    const bd = document.getElementById("op-v88-iplim-backdrop");
    if (!bd) return;
    const fa = isFa();
    const d = state.data;
    if (!d) {
      bd.innerHTML = `<div class="op-tg-shell" dir="${fa ? "rtl" : "ltr"}"><div style="padding:40px;text-align:center;color:#94a3b8;">${fa ? "در حال دریافت وضعیت زنده موتور محدودیت تانل..." : "Loading Tunnel Guard PRO telemetry..."}</div></div>`;
      return;
    }

    const cfg = d.settings || {};
    const st = d.stats || {};
    const logOn = !!d.log_active;
    const tunIps = d.tunnel_ips || [];
    const sessionsObj = d.sessions || {};
    const sessionsList = Object.values(sessionsObj).sort((a, b) =>
      (b.exceeded - a.exceeded) || ((b.paused_until > 0) - (a.paused_until > 0)) || (b.online - a.online) || (b.detected_users - a.detected_users)
    );
    const inbs = d.inbounds_pp || [];
    const logs = d.violations || [];

    const methodLabels = {
      real_ip: fa ? "IP واقعی" : "Real IP",
      tunnel_hwid: fa ? "تانل + HWID" : "Tunnel + HWID",
      tunnel_heuristic: fa ? "هوشمند تانل" : "Tunnel Heuristic",
      xray_live_ip: fa ? "آنلاین Xray + IP" : "Xray Live IP",
      xray_online_hwid: fa ? "آنلاین + HWID" : "Online + HWID",
      xray_online: fa ? "آنلاین Xray" : "Xray Online",
      offline: fa ? "آفلاین" : "Offline"
    };

    const q = (state.query || "").trim().toLowerCase();
    const filteredSessions = sessionsList.filter((s) => {
      if (state.filter === "online" && !s.online) return false;
      if (state.filter === "tunneled" && !s.is_tunneled) return false;
      if (state.filter === "exceeded" && !s.exceeded) return false;
      if (state.filter === "paused" && !(s.paused_until > 0)) return false;
      if (q && !(String(s.email).toLowerCase().includes(q) || (s.real_ips || []).join(" ").includes(q))) return false;
      return true;
    });

    let tabHtml = "";
    if (state.tab === "sessions") {
      tabHtml = `
        <div class="op-tg-toolbar">
          <input type="search" class="op-tg-inp" id="op-tg-search" style="flex:1 1 220px;" placeholder="${fa ? "جستجوی ایمیل کاربر یا IP..." : "Search client email or IP..."}" value="${esc(state.query)}" />
          <div class="op-tg-pills" id="op-tg-filters">
            <button type="button" class="op-tg-pill${state.filter === "all" ? " active" : ""}" data-f="all">${fa ? "همه" : "All"} (${sessionsList.length})</button>
            <button type="button" class="op-tg-pill${state.filter === "online" ? " active" : ""}" data-f="online">${fa ? "آنلاین" : "Online"} (${st.online_now || 0})</button>
            <button type="button" class="op-tg-pill${state.filter === "tunneled" ? " active" : ""}" data-f="tunneled">${fa ? "پشت تانل" : "Tunneled"} (${st.tunneled_now || 0})</button>
            <button type="button" class="op-tg-pill${state.filter === "exceeded" ? " active" : ""}" data-f="exceeded">${fa ? "متخلف" : "Exceeded"} (${st.exceeded_now || 0})</button>
            <button type="button" class="op-tg-pill${state.filter === "paused" ? " active" : ""}" data-f="paused">${fa ? "مسدود موقت" : "Paused"} (${st.paused_now || 0})</button>
          </div>
        </div>
        <div class="op-tg-tbl-wrap">
          <table class="op-tg-tbl">
            <thead>
              <tr>
                <th>${fa ? "کاربر" : "Client"}</th>
                <th>${fa ? "وضعیت" : "Status"}</th>
                <th>${fa ? "کاربر فعال / سقف" : "Detected / Limit"}</th>
                <th>${fa ? "روش تشخیص & IP" : "Detection & IPs"}</th>
                <th>${fa ? "دستگاه‌ها (HWID)" : "Devices"}</th>
                <th>${fa ? "عملیات سریع" : "Quick Actions"}</th>
              </tr>
            </thead>
            <tbody>
              ${filteredSessions.length ? filteredSessions.map((s) => {
                const paused = s.paused_until > Math.floor(Date.now() / 1000);
                const statusBadge = paused
                  ? `<span class="op-tg-badge red">⏸ ${fa ? "توقف موقت" : "Paused"} (${fmtRemain(s.paused_until, fa)})</span>`
                  : s.exceeded
                    ? `<span class="op-tg-badge red">⚠ ${fa ? "تخطی از سقف" : "Exceeded"}</span>`
                    : s.whitelisted
                      ? `<span class="op-tg-badge amber">★ VIP</span>`
                      : s.online
                        ? `<span class="op-tg-badge green">● ${fa ? "آنلاین" : "Online"}</span>`
                        : `<span class="op-tg-badge gray">${fa ? "آفلاین" : "Offline"}</span>`;
                const limTxt = s.limit_ip > 0 ? `${s.detected_users} / ${s.limit_ip}` : `${s.detected_users} / ∞`;
                const ips = (s.real_ips || []).slice(0, 3).join(", ");
                return `
                  <tr>
                    <td>
                      <div style="font-weight:700;color:#f8fafc;direction:ltr;text-align:start;">${esc(s.email)}</div>
                      ${s.strikes > 0 && !paused ? `<div style="font-size:10.5px;color:#fcd34d;">${fa ? "اخطار:" : "Strikes:"} ${s.strikes}/${cfg.strikes_required || 2}</div>` : ""}
                    </td>
                    <td>${statusBadge}</td>
                    <td>
                      <span class="op-tg-badge ${s.exceeded ? "red" : "cyan"}" style="direction:ltr;">${limTxt}</span>
                    </td>
                    <td>
                      <span class="op-tg-badge ${s.is_tunneled ? "amber" : "gray"}">${esc(methodLabels[s.detect_method] || s.detect_method)}</span>
                      ${ips ? `<div style="font-size:10.8px;color:#94a3b8;direction:ltr;margin-top:3px;">${esc(ips)}</div>` : ""}
                    </td>
                    <td>
                      <span class="op-tg-badge gray">${s.device_count || 0}${s.limit_hwid > 0 ? " / " + s.limit_hwid : ""}</span>
                    </td>
                    <td>
                      <div style="display:flex;gap:5px;flex-wrap:wrap;">
                        ${paused
                          ? `<button type="button" class="op-tg-btn ok sm op-tg-act" data-act="unpause" data-em="${esc(s.email)}">${fa ? "رفع مسدودیت" : "Unpause"}</button>`
                          : `<button type="button" class="op-tg-btn err sm op-tg-act" data-act="pause" data-em="${esc(s.email)}">${fa ? "توقف موقت" : "Pause"}</button>`}
                        <button type="button" class="op-tg-btn ${s.whitelisted ? "warn" : ""} sm op-tg-act" data-act="toggle_whitelist" data-em="${esc(s.email)}">${s.whitelisted ? (fa ? "حذف VIP" : "Un-VIP") : "★ VIP"}</button>
                        ${(s.device_count || 0) > 0 ? `<button type="button" class="op-tg-btn sm op-tg-clear-hw" data-em="${esc(s.email)}">${fa ? "پاک HWID" : "Clear HWID"}</button>` : ""}
                      </div>
                    </td>
                  </tr>
                `;
              }).join("") : `<tr><td colspan="6" style="text-align:center;color:#94a3b8;padding:22px;">${fa ? "کاربری در این فیلتر یافت نشد." : "No clients match this filter."}</td></tr>`}
            </tbody>
          </table>
        </div>
      `;
    } else if (state.tab === "settings") {
      tabHtml = `
        <div class="op-tg-grid-2">
          <div class="op-tg-card">
            <div class="op-tg-card-title">⚙️ ${fa ? "رفتار و حساسیت موتور تشخیص" : "Enforcement & Sensitivity"}</div>
            <label class="op-tg-row">
              <div><div class="op-tg-lbl">${fa ? "فعال بودن موتور محدودیت تانل" : "Enable Tunnel Guard Engine"}</div></div>
              <input type="checkbox" class="op-tg-chk" id="op-tg-en" ${cfg.enabled ? "checked" : ""} />
            </label>
            <label class="op-tg-row">
              <div><div class="op-tg-lbl">${fa ? "اعمال خودکار (Auto-Enforce)" : "Auto-Enforce Violations"}</div></div>
              <input type="checkbox" class="op-tg-chk" id="op-tg-ae" ${cfg.auto_enforce ? "checked" : ""} />
            </label>
            <label class="op-tg-row">
              <div><div class="op-tg-lbl">${fa ? "همگام‌سازی سقف HWID با Limit IP" : "Sync HWID Limit with IP Limit"}</div></div>
              <input type="checkbox" class="op-tg-chk" id="op-tg-hw" ${cfg.sync_hwid_with_ip_limit ? "checked" : ""} />
            </label>
            <label class="op-tg-row">
              <div><div class="op-tg-lbl">${fa ? "تشخیص خودکار IP سرورهای Over-Tun/FRP" : "Auto-Detect Over-Tun / FRP Peers"}</div></div>
              <input type="checkbox" class="op-tg-chk" id="op-tg-ot" ${cfg.auto_detect_overtun !== false ? "checked" : ""} />
            </label>
            <div class="op-tg-row">
              <div class="op-tg-lbl">${fa ? "حالت برخورد با متخلف" : "Enforcement Mode"}</div>
              <select class="op-tg-sel" id="op-tg-mode">
                <option value="cooldown"${cfg.enforce_mode === "cooldown" ? " selected" : ""}>${fa ? "توقف موقت با بازگشت خودکار (پیشنهادی)" : "Temporary Cooldown (Recommended)"}</option>
                <option value="monitor"${cfg.enforce_mode === "monitor" ? " selected" : ""}>${fa ? "فقط هشدار و ثبت لاگ (بدون قطع کاربر)" : "Monitor & Alert Only (No Disconnect)"}</option>
                <option value="hard_disable"${cfg.enforce_mode === "hard_disable" ? " selected" : ""}>${fa ? "قطع کامل تا فعال‌سازی دستی ادمین" : "Hard Disable (Manual Restore)"}</option>
              </select>
            </div>
            <div class="op-tg-row">
              <div class="op-tg-lbl">${fa ? "حساسیت تشخیص پشت تانل NAT" : "Tunnel Burst Sensitivity"}</div>
              <select class="op-tg-sel" id="op-tg-sens">
                <option value="conservative"${cfg.tunnel_burst_sensitivity === "conservative" ? " selected" : ""}>${fa ? "محتاط (کمترین خطای کاذب)" : "Conservative (Lowest False Positives)"}</option>
                <option value="balanced"${cfg.tunnel_burst_sensitivity === "balanced" ? " selected" : ""}>${fa ? "متعادل (پیشنهادی)" : "Balanced (Recommended)"}</option>
                <option value="strict"${cfg.tunnel_burst_sensitivity === "strict" ? " selected" : ""}>${fa ? "سخت‌گیر (تشخیص سریع‌تر)" : "Strict (Faster Detection)"}</option>
              </select>
            </div>
          </div>

          <div class="op-tg-card">
            <div class="op-tg-card-title">🛡️ ${fa ? "زمان‌بندی، لیست سفید و IP تانل‌ها" : "Timers, Whitelist & Tunnel IPs"}</div>
            <div class="op-tg-grid-2" style="gap:8px;">
              <div>
                <div class="op-tg-hint">${fa ? "پنجره بررسی (ثانیه)" : "Window (sec)"}</div>
                <input type="number" class="op-tg-inp" style="width:100%;margin-top:4px;" id="op-tg-win" min="30" max="600" value="${Number(cfg.window_seconds || 90)}" />
              </div>
              <div>
                <div class="op-tg-hint">${fa ? "مدت توقف موقت (ثانیه)" : "Cooldown (sec)"}</div>
                <input type="number" class="op-tg-inp" style="width:100%;margin-top:4px;" id="op-tg-cd" min="30" max="86400" value="${Number(cfg.cooldown_seconds || 300)}" />
              </div>
              <div>
                <div class="op-tg-hint">${fa ? "تعداد اخطار تا اعمال (1 تا 5)" : "Strikes Required (1-5)"}</div>
                <input type="number" class="op-tg-inp" style="width:100%;margin-top:4px;" id="op-tg-str" min="1" max="5" value="${Number(cfg.strikes_required || 2)}" />
              </div>
              <div>
                <div class="op-tg-hint">${fa ? "چرخش خودکار لاگ (MB)" : "Auto-Rotate Log (MB)"}</div>
                <input type="number" class="op-tg-inp" style="width:100%;margin-top:4px;" id="op-tg-rot" min="5" max="200" value="${Number(cfg.auto_rotate_log_mb || 15)}" />
              </div>
            </div>
            <div>
              <div class="op-tg-hint">${fa ? "IP سرورهای تانل دستی (هر خط یا با کاما)" : "Manual Tunnel Peer IPs (comma or newline)"}</div>
              <textarea class="op-tg-ta" id="op-tg-tips" rows="2" style="width:100%;margin-top:4px;direction:ltr;">${esc((cfg.tunnel_ips || []).join("\n"))}</textarea>
            </div>
            <div>
              <div class="op-tg-hint">${fa ? "ایمیل کاربران لیست سفید / معاف از محدودیت (VIP Whitelist)" : "Whitelisted Client Emails (exempt from enforcement)"}</div>
              <textarea class="op-tg-ta" id="op-tg-wl" rows="2" style="width:100%;margin-top:4px;direction:ltr;">${esc((cfg.whitelist_emails || []).join("\n"))}</textarea>
            </div>
            <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:4px;">
              <button type="button" class="op-tg-btn" id="op-tg-reset-str">${fa ? "ریست اخطارها" : "Reset Strikes"}</button>
              <button type="button" class="op-tg-btn pri" id="op-tg-save-btn">💾 ${fa ? "ذخیره تنظیمات" : "Save Settings"}</button>
            </div>
          </div>
        </div>
      `;
    } else if (state.tab === "proxy") {
      tabHtml = `
        <div class="op-tg-card">
          <div class="op-tg-card-title">🔗 ${fa ? "مدیریت PROXY Protocol اینباندها (دریافت ۱۰۰٪ دقیق IP واقعی کاربر پشت تانل)" : "Inbound PROXY Protocol (Exact Real-IP Behind FRP/HAProxy/Nginx Tunnels)"}</div>
          <div class="op-tg-hint">${fa ? "نکته مهم: فقط روی اینباندهایی PROXY Protocol را روشن کنید که سرور تانل (FRP / HAProxy / Nginx) نیز با PROXY Protocol به آن متصل می‌شود؛ در غیر این صورت اتصال مستقیم روی آن پورت قطع خواهد شد." : "Warning: Enable PROXY Protocol ONLY on inbounds whose upstream tunnel (FRP/HAProxy/Nginx) sends PROXY headers."}</div>
          <div class="op-tg-tbl-wrap">
            <table class="op-tg-tbl" style="min-width:560px;">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>${fa ? "نام اینباند" : "Remark"}</th>
                  <th>${fa ? "پورت / پروتکل" : "Port / Proto"}</th>
                  <th>${fa ? "وضعیت PROXY Protocol" : "PROXY Protocol"}</th>
                  <th>${fa ? "تغییر وضعیت" : "Toggle"}</th>
                </tr>
              </thead>
              <tbody>
                ${inbs.map((ib) => `
                  <tr>
                    <td>#${ib.id}</td>
                    <td style="font-weight:700;">${esc(ib.remark)}</td>
                    <td style="direction:ltr;">${ib.port} • ${esc((ib.protocol || "").toUpperCase())} (${esc(ib.network)})</td>
                    <td><span class="op-tg-badge ${ib.accept_proxy_protocol ? "green" : "gray"}">${ib.accept_proxy_protocol ? (fa ? "فعال ✓" : "Enabled ✓") : (fa ? "غیرفعال" : "Off")}</span></td>
                    <td>
                      <button type="button" class="op-tg-btn ${ib.accept_proxy_protocol ? "err" : "ok"} sm op-tg-pp-btn" data-id="${ib.id}" data-next="${ib.accept_proxy_protocol ? "0" : "1"}">
                        ${ib.accept_proxy_protocol ? (fa ? "غیرفعال کردن" : "Disable") : (fa ? "فعال کردن" : "Enable")}
                      </button>
                    </td>
                  </tr>
                `).join("")}
              </tbody>
            </table>
          </div>
        </div>
      `;
    } else {
      tabHtml = `
        <div class="op-tg-toolbar">
          <div style="font-size:12.5px;font-weight:700;color:#cbd5e1;">${fa ? "آخرین رویدادها و تخلفات ثبت‌شده" : "Recent Enforcement & Violation Logs"} (${logs.length})</div>
          <button type="button" class="op-tg-btn err sm" id="op-tg-clear-logs">🗑 ${fa ? "پاک‌سازی لاگ‌ها" : "Clear Logs"}</button>
        </div>
        <div class="op-tg-tbl-wrap">
          <table class="op-tg-tbl" style="min-width:640px;">
            <thead>
              <tr>
                <th>${fa ? "زمان" : "Time"}</th>
                <th>${fa ? "کاربر" : "Client"}</th>
                <th>${fa ? "کاربر / سقف" : "Detected / Limit"}</th>
                <th>${fa ? "اقدام" : "Action"}</th>
                <th>${fa ? "توضیح" : "Reason"}</th>
              </tr>
            </thead>
            <tbody>
              ${logs.length ? logs.map((lg) => {
                const act = String(lg.action || "");
                const bCls = /restored|unpause/i.test(act) ? "green" : /alert/i.test(act) ? "amber" : "red";
                return `
                  <tr>
                    <td style="white-space:nowrap;color:#94a3b8;">${fmtRelTime(lg.created_at, fa)}</td>
                    <td style="font-weight:700;direction:ltr;">${esc(lg.email)}</td>
                    <td style="direction:ltr;">${lg.limit_ip ? `${lg.detected_users} / ${lg.limit_ip}` : "—"}</td>
                    <td><span class="op-tg-badge ${bCls}" style="direction:ltr;">${esc(act)}</span></td>
                    <td style="color:#cbd5e1;font-size:11.6px;">${esc(lg.reason)}</td>
                  </tr>
                `;
              }).join("") : `<tr><td colspan="5" style="text-align:center;color:#94a3b8;padding:22px;">${fa ? "هنوز هیچ تخلفی ثبت نشده است." : "No violations recorded yet."}</td></tr>`}
            </tbody>
          </table>
        </div>
      `;
    }

    bd.innerHTML = `
      <div class="op-tg-shell" dir="${fa ? "rtl" : "ltr"}">
        <div class="op-tg-head">
          <div class="op-tg-brand">
            <div class="op-tg-ico">🛡️</div>
            <div>
              <div class="op-tg-title">
                <span>${fa ? "سپر هوشمند محدودیت کاربر پشت تانل" : "Over-Panel Tunnel Guard PRO"}</span>
                <span class="op-tg-ver">ENGINE v${esc(d.engine_version || "2.0-pro")} • 15s</span>
              </div>
              <div class="op-tg-sub">${fa ? "تشخیص هیبریدی کاربران هم‌زمان (Real IP + HWID + رفتار تانل) بدون مسدودسازی IP سرور ایران" : "Hybrid Concurrent User & HWID Enforcement Behind Iran Tunnels — Zero Tunnel IP Bans"}</div>
            </div>
          </div>
          <div class="op-tg-head-acts">
            <button type="button" class="op-tg-btn ${state.autoRefresh ? "ok" : ""}" id="op-tg-auto-btn">${state.autoRefresh ? (fa ? "● رفرش خودکار روشن" : "● Live 8s ON") : (fa ? "رفرش خودکار" : "Live 8s")}</button>
            <button type="button" class="op-tg-btn warn" id="op-tg-enforce-btn">⚡ ${fa ? "اسکن و اعمال آنی" : "Enforce Now"}</button>
            <button type="button" class="op-tg-btn" id="op-tg-ref-btn">⟳ ${fa ? "بروزرسانی" : "Refresh"}</button>
            <button type="button" class="op-tg-close" id="op-tg-close-btn" aria-label="Close">×</button>
          </div>
        </div>

        <div class="op-tg-body">
          <div class="op-tg-kpis">
            <div class="op-tg-kpi">
              <div class="op-tg-kpi-lbl">${fa ? "لاگ اتصال Xray" : "Xray Access Log"}</div>
              <div class="op-tg-kpi-val" style="color:${logOn ? "#6ee7b7" : "#fcd34d"};">
                ${logOn ? (fa ? "فعال ✓" : "Active ✓") : (fa ? "غیرفعال (حالت هیبریدی)" : "Off (Hybrid)")}
              </div>
              <div class="op-tg-kpi-sub">${logOn ? `${d.log_size_kb || 0} KB • Auto-Rotate ${cfg.auto_rotate_log_mb || 15}MB` : (fa ? "برای تشخیص دقیق تانل فعال کنید" : "Enable for full tunnel analytics")}</div>
            </div>
            <div class="op-tg-kpi">
              <div class="op-tg-kpi-lbl">${fa ? "کاربران آنلاین / پشت تانل" : "Online / Tunneled"}</div>
              <div class="op-tg-kpi-val" style="color:#7dd3fc;">${st.online_now || 0} <span style="font-size:12px;color:#94a3b8;">/ ${st.tunneled_now || 0} ${fa ? "تانل" : "tun"}</span></div>
              <div class="op-tg-kpi-sub">${fa ? "کل کاربران:" : "Total:"} ${st.total_clients || 0} • HWID: ${st.total_devices || 0}</div>
            </div>
            <div class="op-tg-kpi">
              <div class="op-tg-kpi-lbl">${fa ? "متخلف / مسدود موقت" : "Exceeded / Paused"}</div>
              <div class="op-tg-kpi-val" style="color:${(st.exceeded_now || st.paused_now) ? "#fda4af" : "#6ee7b7"};">${st.exceeded_now || 0} <span style="font-size:12px;color:#94a3b8;">/ ${st.paused_now || 0}</span></div>
              <div class="op-tg-kpi-sub">${fa ? "حالت:" : "Mode:"} ${esc(cfg.enforce_mode || "cooldown")} • VIP: ${st.whitelisted_count || 0}</div>
            </div>
            <div class="op-tg-kpi">
              <div class="op-tg-kpi-lbl">${fa ? "IP تانل‌های محافظت‌شده" : "Protected Tunnel IPs"}</div>
              <div class="op-tg-kpi-val" style="color:#fde68a;">${tunIps.length}</div>
              <div class="op-tg-kpi-sub">${tunIps.length ? esc(tunIps.slice(0, 2).join(", ")) : (fa ? "خودکار + Over-Tun" : "Auto + Over-Tun")}</div>
            </div>
          </div>

          ${!logOn ? `
            <div class="op-tg-alert-banner">
              <div>⚠️ ${fa ? "لاگ اتصال Xray هنوز فعال نیست — برای تشخیص دقیق کاربران پشت تانل‌های NAT و Over-Tun، با یک کلیک آن را با چرخش خودکار حجم فعال کنید." : "Xray access.log is currently off. Enable it with safe auto-rotation for full tunnel user detection."}</div>
              <button type="button" class="op-tg-btn ok" id="op-tg-enlog-btn">⚡ ${fa ? "فعال‌سازی خودکار لاگ Xray" : "Auto-Enable Xray Access Log"}</button>
            </div>
          ` : `
            <div style="display:flex;justify-content:flex-end;gap:8px;margin-top:-6px;">
              <button type="button" class="op-tg-btn sm" id="op-tg-rotlog-btn">🧹 ${fa ? "تخلیه/چرخش دستی لاگ" : "Rotate Access Log"} (${d.log_size_kb || 0} KB)</button>
            </div>
          `}

          <div class="op-tg-tabs" id="op-tg-tabs">
            <button type="button" class="op-tg-tab${state.tab === "sessions" ? " active" : ""}" data-t="sessions">👥 ${fa ? "کاربران زنده" : "Live Sessions"}</button>
            <button type="button" class="op-tg-tab${state.tab === "settings" ? " active" : ""}" data-t="settings">⚙️ ${fa ? "تنظیمات و لیست سفید" : "Engine & Whitelist"}</button>
            <button type="button" class="op-tg-tab${state.tab === "proxy" ? " active" : ""}" data-t="proxy">🔗 ${fa ? "PROXY Protocol" : "PROXY Protocol"} (${inbs.length})</button>
            <button type="button" class="op-tg-tab${state.tab === "logs" ? " active" : ""}" data-t="logs">📜 ${fa ? "گزارش تخلفات" : "Violation Logs"} (${logs.length})</button>
          </div>

          ${tabHtml}
        </div>
      </div>
    `;

    // Wire events cleanly
    bd.querySelector("#op-tg-close-btn").addEventListener("click", closeModal);
    bd.querySelector("#op-tg-ref-btn").addEventListener("click", () => refreshData(false));
    bd.querySelector("#op-tg-auto-btn").addEventListener("click", () => {
      state.autoRefresh = !state.autoRefresh;
      syncAutoRefreshTimer();
      renderModal();
    });
    bd.querySelector("#op-tg-enforce-btn").addEventListener("click", () =>
      runAdminAction("enforce_now", {}, fa ? "اسکن و بررسی تخلفات با موفقیت انجام شد ✓" : "Enforcement scan completed ✓")
    );

    const enLogBtn = bd.querySelector("#op-tg-enlog-btn");
    if (enLogBtn) {
      enLogBtn.addEventListener("click", async () => {
        enLogBtn.disabled = true;
        enLogBtn.textContent = fa ? "در حال فعال‌سازی..." : "Enabling...";
        const r = await apiCall("enable-access-log", {});
        if (r && r.ok) {
          showToast(fa ? "لاگ اتصال Xray فعال شد ✓" : "Xray access log enabled ✓", false);
          await refreshData(true);
        } else {
          showToast((fa ? "خطا: " : "Error: ") + (r && r.error || "Failed"), true);
          renderModal();
        }
      });
    }

    const rotBtn = bd.querySelector("#op-tg-rotlog-btn");
    if (rotBtn) {
      rotBtn.addEventListener("click", () =>
        runAdminAction("rotate_log", {}, fa ? "لاگ اتصال Xray با موفقیت تخلیه و بهینه شد ✓" : "Access log rotated ✓")
      );
    }

    bd.querySelectorAll("#op-tg-tabs .op-tg-tab").forEach((b) => {
      b.addEventListener("click", () => { state.tab = b.dataset.t; renderModal(); });
    });

    const srch = bd.querySelector("#op-tg-search");
    if (srch) {
      srch.addEventListener("input", () => {
        state.query = srch.value;
        renderModal();
        const again = bd.querySelector("#op-tg-search");
        if (again) { again.focus(); again.setSelectionRange(again.value.length, again.value.length); }
      });
    }
    bd.querySelectorAll("#op-tg-filters .op-tg-pill").forEach((b) => {
      b.addEventListener("click", () => { state.filter = b.dataset.f; renderModal(); });
    });
    bd.querySelectorAll(".op-tg-act").forEach((b) => {
      b.addEventListener("click", () => {
        const act = b.dataset.act, em = b.dataset.em;
        const msg = act === "unpause" ? (fa ? `مسدودیت ${em} رفع شد ✓` : `Restored ${em} ✓`)
          : act === "pause" ? (fa ? `کاربر ${em} موقتاً متوقف شد` : `Paused ${em}`)
          : (fa ? `لیست سفید برای ${em} بروزرسانی شد ✓` : `Updated VIP whitelist for ${em} ✓`);
        runAdminAction(act, { email: em }, msg);
      });
    });
    bd.querySelectorAll(".op-tg-clear-hw").forEach((b) => {
      b.addEventListener("click", async () => {
        const em = b.dataset.em;
        const r = await apiCall("clear-devices", { email: em });
        if (r && r.ok) { showToast(fa ? `دستگاه‌های HWID کاربر ${em} پاک شد ✓` : `Cleared HWIDs for ${em} ✓`, false); refreshData(true); }
        else showToast(fa ? "خطا در پاک‌سازی HWID" : "Failed to clear HWIDs", true);
      });
    });

    const saveBtn = bd.querySelector("#op-tg-save-btn");
    if (saveBtn) {
      saveBtn.addEventListener("click", async () => {
        const splitList = (v) => String(v || "").split(/[\n,;]+/).map((x) => x.trim()).filter(Boolean);
        const payload = {
          enabled: !!bd.querySelector("#op-tg-en").checked,
          auto_enforce: !!bd.querySelector("#op-tg-ae").checked,
          sync_hwid_with_ip_limit: !!bd.querySelector("#op-tg-hw").checked,
          auto_detect_overtun: !!bd.querySelector("#op-tg-ot").checked,
          enforce_mode: bd.querySelector("#op-tg-mode").value,
          tunnel_burst_sensitivity: bd.querySelector("#op-tg-sens").value,
          window_seconds: parseInt(bd.querySelector("#op-tg-win").value, 10) || 90,
          cooldown_seconds: parseInt(bd.querySelector("#op-tg-cd").value, 10) || 300,
          strikes_required: parseInt(bd.querySelector("#op-tg-str").value, 10) || 2,
          auto_rotate_log_mb: parseInt(bd.querySelector("#op-tg-rot").value, 10) || 15,
          tunnel_ips: splitList(bd.querySelector("#op-tg-tips").value),
          whitelist_emails: splitList(bd.querySelector("#op-tg-wl").value)
        };
        const r = await apiCall("save-settings", payload);
        if (r && r.ok) {
          state.data = r;
          renderModal();
          showToast(fa ? "تنظیمات سپر محدودیت تانل ذخیره شد ✓" : "Tunnel Guard settings saved ✓", false);
        } else {
          showToast((fa ? "خطا در ذخیره: " : "Save error: ") + (r && r.error || "Failed"), true);
        }
      });
    }

    const rstrBtn = bd.querySelector("#op-tg-reset-str");
    if (rstrBtn) {
      rstrBtn.addEventListener("click", () =>
        runAdminAction("reset_strikes", {}, fa ? "تمام اخطارهای فعال صفر شدند ✓" : "Strikes cleared ✓")
      );
    }

    bd.querySelectorAll(".op-tg-pp-btn").forEach((b) => {
      b.addEventListener("click", async () => {
        const id = parseInt(b.dataset.id, 10);
        const enable = b.dataset.next === "1";
        const r = await apiCall("toggle-proxy-protocol", { inbound_id: id, enable });
        if (r && r.ok) {
          showToast(fa ? `PROXY Protocol اینباند #${id} بروزرسانی شد ✓` : `Inbound #${id} PROXY Protocol updated ✓`, false);
          refreshData(true);
        } else {
          showToast((fa ? "خطا: " : "Error: ") + (r && r.error || "Failed"), true);
        }
      });
    });

    const clrLogsBtn = bd.querySelector("#op-tg-clear-logs");
    if (clrLogsBtn) {
      clrLogsBtn.addEventListener("click", () =>
        runAdminAction("clear_logs", {}, fa ? "گزارش تخلفات پاک‌سازی شد ✓" : "Violation logs cleared ✓")
      );
    }
  }

  function openTunnelGuardPro() {
    injectStyle();
    let bd = document.getElementById("op-v88-iplim-backdrop");
    if (!bd) {
      bd = document.createElement("div");
      bd.id = "op-v88-iplim-backdrop";
      bd.addEventListener("click", (ev) => { if (ev.target === bd) closeModal(); });
      document.body.appendChild(bd);
    }
    bd.classList.add("is-open");
    renderModal();
    syncAutoRefreshTimer();
    refreshData(false);
  }

  // Intercept #op-inb-iplimit-btn cleanly (ZERO MutationObservers, ZERO background polling!)
  document.addEventListener("click", (ev) => {
    const btn = ev.target && ev.target.closest && ev.target.closest("#op-inb-iplimit-btn");
    if (!btn) return;
    ev.preventDefault();
    ev.stopPropagation();
    if (typeof ev.stopImmediatePropagation === "function") ev.stopImmediatePropagation();
    openTunnelGuardPro();
  }, true);

  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") closeModal();
  });
})();
/* === OP_V88_TUNNEL_GUARD_PRO_END === */
